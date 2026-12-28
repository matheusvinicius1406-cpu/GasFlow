package com.gasflowdriver.updater

import android.Manifest
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageInfo
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import com.facebook.react.bridge.Arguments
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod
import com.facebook.react.modules.core.DeviceEventManagerModule
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.KeyFactory
import java.security.MessageDigest
import java.security.Signature
import java.security.spec.X509EncodedKeySpec
import android.util.Base64
import androidx.core.app.NotificationCompat
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/**
 * ApkUpdater — download, inspeção e instalação do APK de atualização.
 *
 * Segurança:
 * - só aceita URL `https://` (o JS também valida host, aqui é defesa em
 *   profundidade);
 * - grava sempre em `cacheDir/apk-updates` (limpo a cada download);
 * - devolve SHA-256, tamanho, applicationId, versionCode/Name e o certificado
 *   do arquivo para a camada JS comparar com o manifesto e com a instalação;
 * - a instalação usa `PackageInstaller` (API moderna), sempre com confirmação
 *   do usuário — nunca silenciosa.
 */
class ApkUpdaterModule(private val reactContext: ReactApplicationContext) :
    ReactContextBaseJavaModule(reactContext) {

    private val executor = Executors.newSingleThreadExecutor()
    private val cancelled = AtomicBoolean(false)
    private var activeConnection: HttpURLConnection? = null

    private val installReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            val status = intent?.getIntExtra(
                PackageInstaller.EXTRA_STATUS,
                PackageInstaller.STATUS_FAILURE,
            ) ?: PackageInstaller.STATUS_FAILURE
            val payload = Arguments.createMap().apply {
                putString(
                    "status",
                    if (status == PackageInstaller.STATUS_SUCCESS) "success" else "failed",
                )
                putInt("code", status)
                intent?.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)?.let {
                    putString("message", it)
                }
            }
            emit("ApkUpdaterInstallResult", payload)
        }
    }

    override fun getName(): String = "ApkUpdater"

    override fun initialize() {
        super.initialize()
        try {
            val filter = IntentFilter(INSTALL_ACTION)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                reactContext.registerReceiver(
                    installReceiver,
                    filter,
                    Context.RECEIVER_NOT_EXPORTED,
                )
            } else {
                @Suppress("UnspecifiedRegisterReceiverFlag")
                reactContext.registerReceiver(installReceiver, filter)
            }
        } catch (_: Exception) {
            // Sem receiver a instalação ainda abre; só o resultado final não
            // chega ao JS. Não derruba o app por isso.
        }
    }

    override fun invalidate() {
        try {
            reactContext.unregisterReceiver(installReceiver)
        } catch (_: Exception) {
            // já removido
        }
        executor.shutdownNow()
        super.invalidate()
    }

    @ReactMethod
    fun addListener(eventName: String) {
        // exigido pelo NativeEventEmitter (no-op)
    }

    @ReactMethod
    fun removeListeners(count: Int) {
        // exigido pelo NativeEventEmitter (no-op)
    }

    @ReactMethod
    fun download(url: String, fileName: String, promise: Promise) {
        if (!url.startsWith("https://")) {
            promise.reject("E_URL", "O APK de atualização precisa vir por HTTPS.")
            return
        }
        cancelled.set(false)
        executor.execute {
            var output: FileOutputStream? = null
            try {
                val directory = File(reactContext.cacheDir, "apk-updates").apply { mkdirs() }
                directory.listFiles()?.forEach { it.delete() }
                val target = File(directory, sanitize(fileName))

                val connection = (URL(url).openConnection() as HttpURLConnection).apply {
                    instanceFollowRedirects = true
                    connectTimeout = 15_000
                    readTimeout = 30_000
                    setRequestProperty("Accept", "application/octet-stream")
                }
                activeConnection = connection
                connection.connect()

                if (connection.responseCode !in 200..299) {
                    throw IllegalStateException("HTTP ${connection.responseCode}")
                }

                val total = connection.contentLengthLong.coerceAtLeast(-1L)
                val stream = FileOutputStream(target)
                output = stream
                val buffer = ByteArray(64 * 1024)
                var written = 0L
                var lastEmit = 0L

                connection.inputStream.use { input ->
                    while (true) {
                        if (cancelled.get()) throw InterruptedException("cancelado")
                        val read = input.read(buffer)
                        if (read < 0) break
                        stream.write(buffer, 0, read)
                        written += read
                        val now = System.currentTimeMillis()
                        if (now - lastEmit > 150) {
                            lastEmit = now
                            emitProgress(written, total)
                        }
                    }
                }
                stream.flush()
                stream.close()
                output = null
                emitProgress(written, if (total > 0) total else written)
                promise.resolve(target.absolutePath)
            } catch (error: Exception) {
                try {
                    output?.close()
                } catch (_: Exception) {
                    // no-op
                }
                if (cancelled.get()) {
                    promise.reject("E_CANCELLED", "Download cancelado.")
                } else {
                    promise.reject("E_DOWNLOAD", error.message ?: "Falha no download.", error)
                }
            } finally {
                activeConnection?.disconnect()
                activeConnection = null
            }
        }
    }

    @ReactMethod
    fun cancelDownload(promise: Promise) {
        cancelled.set(true)
        activeConnection?.disconnect()
        promise.resolve(true)
    }

    @ReactMethod
    fun verify(path: String, promise: Promise) {
        try {
            val file = File(path)
            if (!file.isFile) throw IllegalArgumentException("APK não encontrado.")

            val pm = reactContext.packageManager
            val flags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                PackageManager.GET_SIGNING_CERTIFICATES
            } else {
                @Suppress("DEPRECATION")
                PackageManager.GET_SIGNATURES
            }
            val info = pm.getPackageArchiveInfo(path, flags)
                ?: throw IllegalArgumentException("APK inválido.")
            val signer = signatureBytes(info, pm)

            val result = Arguments.createMap().apply {
                putDouble("fileSizeBytes", file.length().toDouble())
                putString("sha256", fileSha256(file))
                putString("applicationId", info.packageName)
                putDouble(
                    "versionCode",
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                        info.longVersionCode.toDouble()
                    } else {
                        @Suppress("DEPRECATION")
                        info.versionCode.toDouble()
                    },
                )
                putString("versionName", info.versionName ?: "")
                putString("signerSha256", sha256Hex(signer))
            }
            promise.resolve(result)
        } catch (error: Exception) {
            promise.reject("E_VERIFY", error.message ?: "Falha ao inspecionar o APK.", error)
        }
    }

    @ReactMethod
    fun getInstalledSignerSha256(promise: Promise) {
        try {
            val pm = reactContext.packageManager
            val flags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                PackageManager.GET_SIGNING_CERTIFICATES
            } else {
                @Suppress("DEPRECATION")
                PackageManager.GET_SIGNATURES
            }
            val info = pm.getPackageInfo(reactContext.packageName, flags)
            promise.resolve(sha256Hex(signatureBytes(info, pm)))
        } catch (error: Exception) {
            promise.reject("E_SIGNER", error.message ?: "Falha ao ler a assinatura.", error)
        }
    }

    /**
     * Verifica a assinatura ECDSA P-256/SHA-256 do manifesto OTA (Onda 2).
     * A chave pública (SPKI DER base64) vem da constante embutida no JS
     * (`manifestSignature.ts`); a privada nunca sai da máquina do dono.
     * Qualquer entrada malformada resolve `false` — nunca lança para o JS.
     */
    @ReactMethod
    fun verifyManifestSignature(
        canonicalPayload: String,
        signatureBase64: String,
        publicKeySpkiBase64: String,
        promise: Promise,
    ) {
        val valid = try {
            val keyBytes = Base64.decode(publicKeySpkiBase64, Base64.DEFAULT)
            val publicKey = KeyFactory.getInstance("EC")
                .generatePublic(X509EncodedKeySpec(keyBytes))
            val verifier = Signature.getInstance("SHA256withECDSA")
            verifier.initVerify(publicKey)
            verifier.update(canonicalPayload.toByteArray(Charsets.UTF_8))
            verifier.verify(Base64.decode(signatureBase64, Base64.DEFAULT))
        } catch (e: Exception) {
            false
        }
        promise.resolve(valid)
    }

    @ReactMethod
    fun canRequestPackageInstalls(promise: Promise) {
        try {
            val allowed = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                reactContext.packageManager.canRequestPackageInstalls()
            } else {
                true
            }
            promise.resolve(allowed)
        } catch (error: Exception) {
            promise.reject("E_PERMISSION", error.message ?: "Falha ao consultar permissão.", error)
        }
    }

    @ReactMethod
    fun openInstallPermissionSettings(promise: Promise) {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                val intent = Intent(
                    Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:${reactContext.packageName}"),
                ).apply { addFlags(Intent.FLAG_ACTIVITY_NEW_TASK) }
                reactContext.startActivity(intent)
            }
            promise.resolve(true)
        } catch (error: Exception) {
            promise.reject("E_SETTINGS", error.message ?: "Falha ao abrir as configurações.", error)
        }
    }

    @ReactMethod
    fun install(path: String, promise: Promise) {
        try {
            val file = File(path)
            if (!file.isFile) throw IllegalArgumentException("APK não encontrado.")
            val pm = reactContext.packageManager

            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O &&
                !pm.canRequestPackageInstalls()
            ) {
                promise.resolve(Arguments.createMap().apply {
                    putString("status", "permission_required")
                })
                return
            }

            val archive = pm.getPackageArchiveInfo(path, 0)
                ?: throw IllegalArgumentException("APK inválido.")
            val installer = pm.packageInstaller
            val params = PackageInstaller.SessionParams(
                PackageInstaller.SessionParams.MODE_FULL_INSTALL,
            ).apply {
                setAppPackageName(archive.packageName)
            }
            val sessionId = installer.createSession(params)
            val session = installer.openSession(sessionId)

            session.use { activeSession ->
                activeSession.openWrite("base.apk", 0, file.length()).use { output ->
                    file.inputStream().use { input -> input.copyTo(output) }
                }
                val resultIntent = Intent(INSTALL_ACTION).setPackage(reactContext.packageName)
                val flags = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                    PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_MUTABLE
                } else {
                    PendingIntent.FLAG_UPDATE_CURRENT
                }
                val pending = PendingIntent.getBroadcast(
                    reactContext,
                    sessionId,
                    resultIntent,
                    flags,
                )
                activeSession.commit(pending.intentSender)
            }

            promise.resolve(Arguments.createMap().apply {
                putString("status", "pending")
            })
        } catch (error: Exception) {
            promise.reject("E_INSTALL", error.message ?: "Falha ao instalar o APK.", error)
        }
    }

    /**
     * Publica a notificação Android de atualização disponível.
     *
     * Regras: respeita POST_NOTIFICATIONS (Android 13+), não repete a mesma
     * versão (last notified versionCode em SharedPreferences) e abre o app com
     * o extra `gasflow.openUpdate` para mostrar a tela de atualização.
     */
    @ReactMethod
    fun notifyUpdateAvailable(
        versionName: String,
        versionCode: Int,
        required: Boolean,
        promise: Promise,
    ) {
        try {
            val context = reactContext
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
                context.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) !=
                PackageManager.PERMISSION_GRANTED
            ) {
                promise.resolve(false)
                return
            }
            val prefs = context.getSharedPreferences("gasflow_updater", Context.MODE_PRIVATE)
            if (prefs.getInt("notified_version_code", 0) >= versionCode) {
                promise.resolve(false)
                return
            }
            val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                manager.createNotificationChannel(
                    NotificationChannel(
                        "gasflow_updates",
                        "Atualizações do GasFlow",
                        NotificationManager.IMPORTANCE_DEFAULT,
                    ),
                )
            }
            val intent = Intent(context, Class.forName("com.gasflowdriver.MainActivity")).apply {
                flags = Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_CLEAR_TOP
                putExtra("gasflow.openUpdate", true)
            }
            val pending = PendingIntent.getActivity(
                context,
                7101,
                intent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            val title = if (required) {
                "Atualização obrigatória do GasFlow"
            } else {
                "Nova atualização do GasFlow"
            }
            val text = if (required) {
                "Versão $versionName disponível — instale para continuar."
            } else {
                "Versão $versionName disponível. Toque para atualizar."
            }
            val notification = NotificationCompat.Builder(context, "gasflow_updates")
                .setSmallIcon(context.applicationInfo.icon)
                .setContentTitle(title)
                .setContentText(text)
                .setContentIntent(pending)
                .setAutoCancel(true)
                .setOnlyAlertOnce(true)
                .build()
            manager.notify(7101, notification)
            prefs.edit().putInt("notified_version_code", versionCode).apply()
            promise.resolve(true)
        } catch (error: Exception) {
            promise.resolve(false)
        }
    }

    /** Indica se o app foi aberto tocando na notificação de atualização. */
    @ReactMethod
    fun consumeUpdateLaunchIntent(promise: Promise) {
        val activity = currentActivity
        if (activity == null) {
            promise.resolve(false)
            return
        }
        val intent = activity.intent
        val flag = intent?.getBooleanExtra("gasflow.openUpdate", false) ?: false
        if (flag) intent?.removeExtra("gasflow.openUpdate")
        promise.resolve(flag)
    }

    private fun signatureBytes(info: PackageInfo, pm: PackageManager): ByteArray {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            val signingInfo = info.signingInfo
                ?: throw IllegalStateException("APK sem assinatura.")
            val signers = signingInfo.apkContentsSigners
            return signers.firstOrNull()?.toByteArray()
                ?: throw IllegalStateException("APK sem assinatura.")
        }
        @Suppress("DEPRECATION")
        val signatures = info.signatures
        return signatures?.firstOrNull()?.toByteArray()
            ?: throw IllegalStateException("APK sem assinatura.")
    }

    private fun fileSha256(file: File): String {
        val digest = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { input ->
            val buffer = ByteArray(64 * 1024)
            while (true) {
                val read = input.read(buffer)
                if (read < 0) break
                digest.update(buffer, 0, read)
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) }
    }

    private fun sha256Hex(bytes: ByteArray): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(bytes)
        return digest.joinToString("") { "%02x".format(it) }
    }

    private fun emitProgress(bytes: Long, total: Long) {
        val payload = Arguments.createMap().apply {
            putDouble("bytes", bytes.toDouble())
            putDouble("totalBytes", total.toDouble())
        }
        emit("ApkUpdaterProgress", payload)
    }

    private fun emit(event: String, payload: com.facebook.react.bridge.WritableMap) {
        if (!reactContext.hasActiveReactInstance()) return
        reactContext
            .getJSModule(DeviceEventManagerModule.RCTDeviceEventEmitter::class.java)
            .emit(event, payload)
    }

    private fun sanitize(name: String): String {
        val cleaned = name.replace(Regex("[^A-Za-z0-9._-]"), "_")
        return if (cleaned.endsWith(".apk")) cleaned else "$cleaned.apk"
    }

    private companion object {
        const val INSTALL_ACTION = "com.gasflowdriver.updater.INSTALL_RESULT"
    }
}

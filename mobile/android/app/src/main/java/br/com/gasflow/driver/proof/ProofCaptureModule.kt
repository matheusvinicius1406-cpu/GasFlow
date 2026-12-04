package br.com.gasflow.driver.proof

import android.app.Activity
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.net.Uri
import android.provider.MediaStore
import androidx.core.content.FileProvider
import com.facebook.react.bridge.ActivityEventListener
import com.facebook.react.bridge.Arguments
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod
import com.facebook.react.bridge.ReadableArray
import com.facebook.react.bridge.ReadableMap
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.UUID

/**
 * Captura de comprovante sem dependência nativa de terceiros.
 *
 * - `capturePhoto()`: abre o app de câmera do aparelho via
 *   `MediaStore.ACTION_IMAGE_CAPTURE` com saída em arquivo próprio
 *   (`FileProvider`). Nenhuma permissão de câmera é declarada — quem tira a
 *   foto é o app de câmera do usuário, e o Android não exige CAMERA para isso.
 *   A imagem é reduzida para no máximo 1600 px e recomprimida em JPEG 80.
 * - `renderSignature()`: rasteriza os traços desenhados na tela (PanResponder
 *   no JS, sem lib de assinatura) em PNG branco com traço preto. A assinatura
 *   nunca sai do aparelho sem ação explícita de envio.
 *
 * Os arquivos ficam em `cacheDir/proofs/` — o app pode apagá-los a qualquer
 * momento; o envio é feito pelo JS (`uploadDeliveryProof`).
 */
class ProofCaptureModule(private val context: ReactApplicationContext) :
    ReactContextBaseJavaModule(context), ActivityEventListener {

    companion object {
        private const val CAPTURE_REQUEST = 4711
        private const val MAX_DIMENSION = 1600
        private const val JPEG_QUALITY = 80
        private const val AUTHORITY_SUFFIX = ".proofprovider"
    }

    private var pendingPromise: Promise? = null
    private var pendingFile: File? = null

    init {
        context.addActivityEventListener(this)
    }

    override fun getName(): String = "GasFlowProofCapture"

    override fun invalidate() {
        context.removeActivityEventListener(this)
        pendingPromise = null
        pendingFile = null
        super.invalidate()
    }

    private fun proofsDir(): File {
        val dir = File(context.cacheDir, "proofs")
        if (!dir.exists()) dir.mkdirs()
        return dir
    }

    private fun fileToResult(file: File, mimeType: String): Map<String, Any> {
        val options = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(file.absolutePath, options)
        return mapOf(
            "uri" to "file://" + file.absolutePath,
            "path" to file.absolutePath,
            "name" to file.name,
            "mimeType" to mimeType,
            "sizeBytes" to file.length(),
            "width" to options.outWidth,
            "height" to options.outHeight,
        )
    }

    @ReactMethod
    fun capturePhoto(promise: Promise) {
        val activity: Activity? = currentActivity
        if (activity == null) {
            promise.reject("E_NO_ACTIVITY", "Nenhuma activity ativa para abrir a câmera.")
            return
        }
        if (pendingPromise != null) {
            promise.reject("E_BUSY", "Já existe uma captura em andamento.")
            return
        }

        val target = File(proofsDir(), "photo_${UUID.randomUUID()}.jpg")
        val uri: Uri = FileProvider.getUriForFile(
            context,
            context.packageName + AUTHORITY_SUFFIX,
            target,
        )
        val intent = Intent(MediaStore.ACTION_IMAGE_CAPTURE).apply {
            putExtra(MediaStore.EXTRA_OUTPUT, uri)
            addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION or Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }

        pendingPromise = promise
        pendingFile = target
        try {
            activity.startActivityForResult(intent, CAPTURE_REQUEST)
        } catch (exc: Exception) {
            // Sem app de câmera instalado ou intent recusado.
            pendingPromise = null
            pendingFile = null
            promise.reject("E_NO_CAMERA", "Não foi possível abrir a câmera do aparelho.")
        }
    }

    override fun onActivityResult(activity: Activity?, requestCode: Int, resultCode: Int, data: Intent?) {
        if (requestCode != CAPTURE_REQUEST) return
        val promise = pendingPromise ?: return
        val target = pendingFile
        pendingPromise = null
        pendingFile = null

        if (resultCode != Activity.RESULT_OK || target == null || !target.isFile || target.length() == 0L) {
            target?.delete()
            promise.reject("E_CANCELLED", "Captura cancelada.")
            return
        }

        try {
            val normalized = normalize(target)
            target.delete()
            promise.resolve(Arguments.makeNativeMap(fileToResult(normalized, "image/jpeg")))
        } catch (exc: Exception) {
            target.delete()
            promise.reject("E_CAPTURE_FAILED", "Falha ao processar a foto: ${exc.message}")
        }
    }

    override fun onNewIntent(intent: Intent?) = Unit

    /** Reduz para no máximo 1600 px no lado maior e recomprime (remove EXIF). */
    private fun normalize(source: File): File {
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(source.absolutePath, bounds)
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) {
            throw IllegalStateException("imagem ilegível")
        }

        var sample = 1
        var largest = maxOf(bounds.outWidth, bounds.outHeight)
        while (largest / (sample * 2) >= MAX_DIMENSION) sample *= 2

        val decoded = BitmapFactory.decodeFile(
            source.absolutePath,
            BitmapFactory.Options().apply { inSampleSize = sample },
        ) ?: throw IllegalStateException("imagem ilegível")

        val scale = MAX_DIMENSION.toFloat() / maxOf(decoded.width, decoded.height)
        val scaled = if (scale < 1f) {
            Bitmap.createScaledBitmap(
                decoded,
                (decoded.width * scale).toInt().coerceAtLeast(1),
                (decoded.height * scale).toInt().coerceAtLeast(1),
                true,
            )
        } else {
            decoded
        }

        val out = File(proofsDir(), "photo_${UUID.randomUUID()}.jpg")
        out.outputStream().use { stream ->
            scaled.compress(Bitmap.CompressFormat.JPEG, JPEG_QUALITY, stream)
        }
        if (scaled !== decoded) scaled.recycle()
        decoded.recycle()
        return out
    }

    /**
     * Rasteriza traços em PNG. `options`:
     * `{ strokes: [[{x,y}, ...], ...], width, height, strokeWidth?, background? }`
     */
    @ReactMethod
    fun renderSignature(options: ReadableMap, promise: Promise) {
        try {
            val width = if (options.hasKey("width")) options.getInt("width") else 0
            val height = if (options.hasKey("height")) options.getInt("height") else 0
            if (width < 32 || height < 32) {
                promise.reject("E_INVALID_SIZE", "Área de assinatura inválida.")
                return
            }
            if (!options.hasKey("strokes")) {
                promise.reject("E_EMPTY", "Nenhum traço para assinar.")
                return
            }

            val scale = context.resources.displayMetrics.density
            val strokeWidth = (if (options.hasKey("strokeWidth")) options.getDouble("strokeWidth") else 3.0) * scale
            val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
            val canvas = Canvas(bitmap)
            canvas.drawColor(Color.WHITE)

            val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                color = Color.BLACK
                style = Paint.Style.STROKE
                this.strokeWidth = strokeWidth.toFloat()
                strokeCap = Paint.Cap.ROUND
                strokeJoin = Paint.Join.ROUND
            }

            val strokes: ReadableArray = options.getArray("strokes") ?: Arguments.createArray()
            var points = 0
            for (i in 0 until strokes.size()) {
                val stroke = strokes.getArray(i) ?: continue
                if (stroke.size() == 0) continue

                val path = Path()
                for (j in 0 until stroke.size()) {
                    val point = stroke.getMap(j) ?: continue
                    val x = point.getDouble("x").toFloat()
                    val y = point.getDouble("y").toFloat()
                    if (j == 0) path.moveTo(x, y) else path.lineTo(x, y)
                    points++
                }
                // Traço de um único ponto: desenha um círculo mínimo.
                if (stroke.size() == 1) {
                    val p = stroke.getMap(0)
                    if (p != null) canvas.drawCircle(p.getDouble("x").toFloat(), p.getDouble("y").toFloat(), strokeWidth.toFloat() / 2f, paint)
                } else {
                    canvas.drawPath(path, paint)
                }
            }

            if (points == 0) {
                bitmap.recycle()
                promise.reject("E_EMPTY", "Nenhum traço para assinar.")
                return
            }

            val out = File(proofsDir(), "signature_${UUID.randomUUID()}.png")
            out.outputStream().use { stream ->
                bitmap.compress(Bitmap.CompressFormat.PNG, 100, stream)
            }
            bitmap.recycle()
            promise.resolve(Arguments.makeNativeMap(fileToResult(out, "image/png")))
        } catch (exc: Exception) {
            promise.reject("E_SIGNATURE_FAILED", "Falha ao gerar a assinatura: ${exc.message}")
        }
    }

    /** Limpa arquivos temporários de comprovantes (chamado ao fechar a tela). */
    @ReactMethod
    fun clearCache(promise: Promise) {
        try {
            proofsDir().listFiles()?.forEach { it.delete() }
            promise.resolve(true)
        } catch (exc: Exception) {
            promise.resolve(false)
        }
    }

    /** Base64 opcional (diagnóstico/backup); o upload usa o arquivo direto. */
    @ReactMethod
    fun readAsBase64(path: String, promise: Promise) {
        try {
            val file = File(path)
            if (!file.isFile) {
                promise.reject("E_NOT_FOUND", "Arquivo inexistente.")
                return
            }
            val bytes = file.readBytes()
            val encoded = android.util.Base64.encodeToString(bytes, android.util.Base64.NO_WRAP)
            promise.resolve(encoded)
        } catch (exc: Exception) {
            promise.reject("E_READ_FAILED", exc.message)
        }
    }
}

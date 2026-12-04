package br.com.gasflow.driver.background

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.content.ContextCompat
import com.facebook.react.bridge.Arguments
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod
import com.facebook.react.bridge.ReadableMap
import com.facebook.react.modules.core.DeviceEventManagerModule

/**
 * Bridge do serviço de localização em segundo plano.
 *
 * Contrato consumido por `mobile/src/logic/nativeBackgroundLocation.ts`:
 * - `start({ intervalSeconds, deliveryId }) -> Boolean`
 * - `stop() -> Boolean`
 * - `getStatus() -> { running: Boolean }`
 * - evento `GasFlowLocation` com o mesmo payload de `DriverLocationPoint`.
 *
 * Não solicita permissão: quem pede é o app (fluxo já existente). Se a
 * permissão não estiver concedida, `start` devolve `false` — nunca força nada.
 */
class BackgroundLocationModule(private val context: ReactApplicationContext) :
    ReactContextBaseJavaModule(context) {

    private val locationListener: (Map<String, Any?>) -> Unit = { payload ->
        val map = Arguments.createMap().apply {
            putDouble("latitude", (payload["latitude"] as? Double) ?: 0.0)
            putDouble("longitude", (payload["longitude"] as? Double) ?: 0.0)
            (payload["accuracy"] as? Double)?.let { putDouble("accuracy", it) }
            (payload["speedKmh"] as? Double)?.let { putDouble("speedKmh", it) }
            (payload["heading"] as? Double)?.let { putDouble("heading", it) }
            putDouble("timestamp", (payload["timestamp"] as? Long)?.toDouble() ?: 0.0)
            putString("provider", payload["provider"] as? String)
            putBoolean("background", true)
        }
        if (context.hasActiveReactInstance()) {
            context
                .getJSModule(DeviceEventManagerModule.RCTDeviceEventEmitter::class.java)
                .emit("GasFlowLocation", map)
        }
    }

    override fun getName(): String = "GasFlowBackgroundLocation"

    private fun hasLocationPermission(): Boolean {
        val fine = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION)
        val coarse = ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION)
        return fine == PackageManager.PERMISSION_GRANTED || coarse == PackageManager.PERMISSION_GRANTED
    }

    private fun hasNotificationPermission(): Boolean {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) return true
        return ContextCompat.checkSelfPermission(
            context,
            Manifest.permission.POST_NOTIFICATIONS,
        ) == PackageManager.PERMISSION_GRANTED
    }

    @ReactMethod
    fun start(options: ReadableMap?, promise: Promise) {
        if (!hasLocationPermission()) {
            promise.resolve(false)
            return
        }
        if (!hasNotificationPermission()) {
            // Sem notificação o usuário não veria o rastreamento: recusa.
            promise.resolve(false)
            return
        }
        val interval = if (options != null && options.hasKey("intervalSeconds")) {
            options.getInt("intervalSeconds")
        } else {
            30
        }

        TrackingService.listener = locationListener
        val intent = Intent(context, TrackingService::class.java).apply {
            action = TrackingService.ACTION_START
            putExtra(TrackingService.EXTRA_INTERVAL_SECONDS, interval)
            if (options != null && options.hasKey("deliveryId")) {
                putExtra(TrackingService.EXTRA_DELIVERY_ID, options.getString("deliveryId"))
            }
        }
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                context.startForegroundService(intent)
            } else {
                context.startService(intent)
            }
            promise.resolve(true)
        } catch (exc: Exception) {
            // Ex.: ForegroundServiceStartNotAllowedException com app em background.
            TrackingService.listener = null
            promise.resolve(false)
        }
    }

    @ReactMethod
    fun stop(promise: Promise) {
        TrackingService.listener = null
        try {
            val stopped = context.startService(
                Intent(context, TrackingService::class.java).setAction(TrackingService.ACTION_STOP),
            )
            if (stopped == null) {
                // Processo do serviço já morto: garante que nada ficou vivo.
                context.stopService(Intent(context, TrackingService::class.java))
            }
            promise.resolve(true)
        } catch (exc: Exception) {
            // startService pode falhar com app em background (Android 8+);
            // stopService continua permitido e encerra o serviço.
            promise.resolve(context.stopService(Intent(context, TrackingService::class.java)))
        }
    }

    @ReactMethod
    fun getStatus(promise: Promise) {
        val result = Arguments.createMap()
        result.putBoolean("running", TrackingService.running)
        promise.resolve(result)
    }

    @ReactMethod
    fun isAvailable(promise: Promise) {
        promise.resolve(hasLocationPermission())
    }

    // Requerido pelo RN quando o módulo emite eventos.
    @ReactMethod
    fun addListener(eventName: String) = Unit

    @ReactMethod
    fun removeListeners(count: Int) = Unit
}

package br.com.gasflow.driver.background

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Build
import android.os.Bundle
import android.os.IBinder
import android.os.Looper
import androidx.core.app.NotificationCompat
import java.util.concurrent.Executors
import java.util.concurrent.ScheduledExecutorService
import java.util.concurrent.TimeUnit

/**
 * Serviço de localização em primeiro plano (tipo `location`).
 *
 * Escolhas deliberadas:
 * - **LocationManager do framework**: zero dependência paga e funciona sem
 *   Google Play Services. `FusedLocationProvider` pode ser plugado depois sem
 *   mudar o contrato (ver README).
 * - **Notificação persistente obrigatória** e texto explícito: não existe
 *   rastreamento oculto.
 * - O serviço só é iniciado por ação do entregador com rota ativa
 *   (`startForegroundService` a partir de Activity visível). Ele não escuta
 *   BOOT_COMPLETED e não se reinicia sozinho.
 * - Precisão/velocidade ficam disponíveis no ponto; o filtro de qualidade e a
 *   fila offline são do JS (`logic/tracking.ts`), que já os testa.
 *
 * Integrado ao build na Fase 4 (`:app:assembleDebug` verde, ver
 * docs/driver-pro/RELATORIO-APRIMORAMENTO-DRIVER.md §36).
 */
class TrackingService : Service() {

    companion object {
        const val CHANNEL_ID = "gasflow_tracking"
        const val NOTIFICATION_ID = 4101
        const val ACTION_START = "br.com.gasflow.driver.background.START"
        const val ACTION_STOP = "br.com.gasflow.driver.background.STOP"
        const val EXTRA_INTERVAL_SECONDS = "interval_seconds"
        const val EXTRA_DELIVERY_ID = "delivery_id"
        const val ACTION_LOCATION = "br.com.gasflow.driver.background.LOCATION"

        /** Callback estático para o bridge; definido pelo módulo React. */
        @Volatile
        var listener: ((Map<String, Any?>) -> Unit)? = null

        @Volatile
        var running: Boolean = false
            private set
    }

    private var locationManager: LocationManager? = null
    private var scheduler: ScheduledExecutorService? = null
    private var lastEmittedAt = 0L
    private var lastLat: Double? = null
    private var lastLng: Double? = null

    private val locationListener = object : LocationListener {
        override fun onLocationChanged(location: Location) {
            emit(location)
        }

        @Deprecated("Deprecated in API 29")
        override fun onStatusChanged(provider: String?, status: Int, extras: Bundle?) = Unit
        override fun onProviderEnabled(provider: String) = Unit
        override fun onProviderDisabled(provider: String) = Unit
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        createChannel()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> {
                stopTracking()
                return START_NOT_STICKY
            }
            ACTION_START -> startTracking(intent.getIntExtra(EXTRA_INTERVAL_SECONDS, 30))
            else -> startTracking(30)
        }
        return START_NOT_STICKY // nunca reinicia sozinho após o processo morrer
    }

    private fun startTracking(intervalSeconds: Int) {
        if (running) return
        val safeInterval = intervalSeconds.coerceIn(10, 300)

        val notification = buildNotification()
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
            } else {
                startForeground(NOTIFICATION_ID, notification)
            }
        } catch (exc: Exception) {
            // Ex.: SecurityException (permissão revogada) ou restrição de FGS do
            // OEM. Sem notificação não há rastreamento: encerra em vez de
            // continuar capturando em silêncio.
            stopSelf()
            return
        }

        val manager = getSystemService(Context.LOCATION_SERVICE) as LocationManager
        locationManager = manager
        val provider = when {
            manager.isProviderEnabled(LocationManager.GPS_PROVIDER) -> LocationManager.GPS_PROVIDER
            manager.isProviderEnabled(LocationManager.NETWORK_PROVIDER) -> LocationManager.NETWORK_PROVIDER
            else -> null
        }
        if (provider == null) {
            stopTracking()
            return
        }

        try {
            manager.requestLocationUpdates(
                provider,
                safeInterval * 1000L,
                10f,
                locationListener,
                Looper.getMainLooper(),
            )
        } catch (security: SecurityException) {
            // Permissão revogada em runtime: encerra sem insistir.
            stopTracking()
            return
        }

        // Sleep/Samsung: um tick periódico mantém a janela viva enquanto o
        // serviço estiver em primeiro plano (não contorna política de OEM).
        scheduler = Executors.newSingleThreadScheduledExecutor().also { executor ->
            executor.scheduleWithFixedDelay({
                if (!running) return@scheduleWithFixedDelay
                try {
                    val last = manager.getLastKnownLocation(provider)
                    if (last != null) emit(last)
                } catch (_: SecurityException) {
                    stopTracking()
                }
            }, safeInterval.toLong(), safeInterval.toLong(), TimeUnit.SECONDS)
        }
        running = true
    }

    private fun emit(location: Location) {
        val now = System.currentTimeMillis()
        // Dedupe mínimo: posição idêntica em menos de 5 s não vale rede.
        if (now - lastEmittedAt < 5_000 && location.latitude == lastLat && location.longitude == lastLng) {
            return
        }
        lastEmittedAt = now
        lastLat = location.latitude
        lastLng = location.longitude
        val payload = mapOf(
            "latitude" to location.latitude,
            "longitude" to location.longitude,
            "accuracy" to if (location.hasAccuracy()) location.accuracy.toDouble() else null,
            "speedKmh" to if (location.hasSpeed()) location.speed * 3.6 else null,
            "heading" to if (location.hasBearing()) location.bearing.toDouble() else null,
            "timestamp" to now,
            "provider" to location.provider,
            "background" to true,
        )
        listener?.invoke(payload)
        sendBroadcast(Intent(ACTION_LOCATION).setPackage(packageName).putExtra("payload", HashMap(payload)))
    }

    private fun stopTracking() {
        try {
            locationManager?.removeUpdates(locationListener)
        } catch (_: SecurityException) {
            // já sem permissão
        }
        scheduler?.shutdownNow()
        scheduler = null
        running = false
        stopForeground(STOP_FOREGROUND_REMOVE)
        stopSelf()
    }

    override fun onDestroy() {
        stopTracking()
        super.onDestroy()
    }

    private fun createChannel() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val manager = getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channel = NotificationChannel(
            CHANNEL_ID,
            "Rastreamento em rota",
            NotificationManager.IMPORTANCE_LOW,
        ).apply {
            description = "Avisa que sua localização está sendo enviada durante a entrega."
            setShowBadge(false)
        }
        manager.createNotificationChannel(channel)
    }

    private fun buildNotification(): Notification {
        val openApp = packageManager.getLaunchIntentForPackage(packageName)
        val pending = openApp?.let {
            PendingIntent.getActivity(
                this,
                0,
                it,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
        }
        val stop = PendingIntent.getService(
            this,
            1,
            Intent(this, TrackingService::class.java).setAction(ACTION_STOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
        )
        return NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle("GasFlow — rota em andamento")
            .setContentText("Sua localização está sendo enviada enquanto você está em rota.")
            .setSmallIcon(android.R.drawable.ic_menu_mylocation)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setContentIntent(pending)
            .addAction(0, "Encerrar", stop)
            .build()
    }
}

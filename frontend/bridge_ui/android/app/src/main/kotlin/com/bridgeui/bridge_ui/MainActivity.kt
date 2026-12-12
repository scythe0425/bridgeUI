package com.bridgeui.bridge_ui

import android.annotation.SuppressLint
import android.app.Activity
import android.app.usage.UsageEvents
import android.app.usage.UsageStatsManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.ServiceConnection
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.PixelFormat
import android.hardware.display.DisplayManager
import android.media.ImageReader
import android.media.projection.MediaProjection
import android.media.projection.MediaProjectionManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.util.DisplayMetrics
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel
import java.io.ByteArrayOutputStream

class MainActivity : FlutterActivity() {
    private val channelName = "com.bridgeui/capture"
    private val projectionRequestCode = 100

    private var projectionManager: MediaProjectionManager? = null
    private var mediaProjection: MediaProjection? = null
    private var pendingResult: MethodChannel.Result? = null
    private var lastCaptureBytes: ByteArray? = null
    private var pendingProjectionResultCode: Int = 0
    private var pendingProjectionData: Intent? = null
    private var serviceConnection: ServiceConnection? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        projectionManager =
            getSystemService(Context.MEDIA_PROJECTION_SERVICE) as MediaProjectionManager

        MethodChannel(
            flutterEngine.dartExecutor.binaryMessenger,
            channelName,
        ).setMethodCallHandler { call, result ->
            when (call.method) {
                "requestCapturePermission" -> {
                    pendingResult = result
                    // Android 14+: 포그라운드 서비스는 권한 허가 후(onActivityResult)에 시작해야 함
                    @Suppress("DEPRECATION")
                    startActivityForResult(
                        projectionManager!!.createScreenCaptureIntent(),
                        projectionRequestCode,
                    )
                }
                "getLastCapture" -> result.success(lastCaptureBytes)
                "getForegroundApp" -> result.success(getForegroundApp())
                else -> result.notImplemented()
            }
        }
    }

    /// Android 14+: 서비스 시작 후 바인딩으로 startForeground() 완료를 확인한 뒤
    /// getMediaProjection()을 호출합니다.
    private fun startAndBindProjectionService() {
        val intent = Intent(this, MediaProjectionForegroundService::class.java)
        startForegroundService(intent)
        val conn = object : ServiceConnection {
            override fun onServiceConnected(name: ComponentName?, binder: android.os.IBinder?) {
                serviceConnection?.let { unbindService(it) }
                serviceConnection = null
                val pData = pendingProjectionData ?: run {
                    pendingResult?.error("CAPTURE_FAILED", "캡처 데이터 없음", null)
                    pendingResult = null
                    return
                }
                // 서비스가 startForeground() 완료 후 이 시점에 getMediaProjection() 안전
                mediaProjection = projectionManager!!.getMediaProjection(pendingProjectionResultCode, pData)
                captureScreen()
            }
            override fun onServiceDisconnected(name: ComponentName?) {}
        }
        serviceConnection = conn
        bindService(intent, conn, Context.BIND_AUTO_CREATE)
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        @Suppress("DEPRECATION")
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != projectionRequestCode) return

        if (resultCode == Activity.RESULT_OK && data != null) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                // Android 14+: 서비스가 startForeground() 완료 후 getMediaProjection() 호출
                pendingProjectionResultCode = resultCode
                pendingProjectionData = data
                startAndBindProjectionService()
            } else {
                mediaProjection = projectionManager!!.getMediaProjection(resultCode, data)
                captureScreen()
            }
        } else {
            pendingResult?.error("PERMISSION_DENIED", "화면 캡처 권한이 거부되었습니다", null)
            pendingResult = null
        }
    }

    @SuppressLint("WrongConstant")
    private fun captureScreen() {
        val metrics = DisplayMetrics()
        @Suppress("DEPRECATION")
        windowManager.defaultDisplay.getMetrics(metrics)
        val width = metrics.widthPixels
        val height = metrics.heightPixels
        val density = metrics.densityDpi

        val handler = Handler(Looper.getMainLooper())
        val imageReader = ImageReader.newInstance(width, height, PixelFormat.RGBA_8888, 2)

        // Android 14+(API 34+) 요구사항: createVirtualDisplay 전에 콜백 등록 필수
        mediaProjection!!.registerCallback(object : MediaProjection.Callback() {}, handler)

        val virtualDisplay = mediaProjection!!.createVirtualDisplay(
            "bridgeUI_capture",
            width, height, density,
            DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
            imageReader.surface, null, null,
        )

        // 디스플레이가 렌더링될 시간을 확보한 뒤 프레임 캡처
        handler.postDelayed({
            val image = imageReader.acquireLatestImage()
            if (image != null) {
                val plane = image.planes[0]
                val rowPadding = plane.rowStride - plane.pixelStride * width
                val bitmap = Bitmap.createBitmap(
                    width + rowPadding / plane.pixelStride,
                    height,
                    Bitmap.Config.ARGB_8888,
                )
                bitmap.copyPixelsFromBuffer(plane.buffer)
                image.close()

                val stream = ByteArrayOutputStream()
                Bitmap.createBitmap(bitmap, 0, 0, width, height)
                    .compress(Bitmap.CompressFormat.PNG, 90, stream)
                lastCaptureBytes = stream.toByteArray()

                virtualDisplay?.release()
                mediaProjection?.stop()
                mediaProjection = null
                stopForegroundService()

                pendingResult?.success(lastCaptureBytes)
            } else {
                virtualDisplay?.release()
                mediaProjection?.stop()
                mediaProjection = null
                stopForegroundService()
                pendingResult?.error("CAPTURE_FAILED", "화면 캡처에 실패했습니다", null)
            }
            pendingResult = null
        }, 300L)
    }

    private fun stopForegroundService() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            stopService(Intent(this, MediaProjectionForegroundService::class.java))
        }
    }

    /// UsageStatsManager로 직전 실행 앱의 패키지명과 앱 이름을 반환합니다.
    /// PACKAGE_USAGE_STATS 권한이 없으면 빈 값을 반환합니다.
    ///
    /// 사용 이벤트에서 마지막으로 화면에 올라온(RESUMED) 앱을 고릅니다.
    /// 예전처럼 UsageStats.lastTimeUsed로 고르면 실행 중인 앱은 값이 열 때 시각에 머물러 있고,
    /// 홈 화면은 떠난 시각으로 갱신돼 런처가 잡혔습니다 (2026-12-12 실기기에서 20건 중 10건).
    /// 런처·시스템 UI·bridge_ui 자신은 제외합니다.
    private fun getForegroundApp(): Map<String, String> {
        return try {
            val usm = getSystemService(USAGE_STATS_SERVICE) as UsageStatsManager
            val now = System.currentTimeMillis()
            val excluded = homePackages() + setOf(packageName, "com.android.systemui")
            val resumedType = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                UsageEvents.Event.ACTIVITY_RESUMED
            } else {
                @Suppress("DEPRECATION") UsageEvents.Event.MOVE_TO_FOREGROUND
            }

            var prevPackage = ""
            val events = usm.queryEvents(now - 10 * 60_000L, now)
            val event = UsageEvents.Event()
            while (events.hasNextEvent()) {
                events.getNextEvent(event)
                if (event.eventType == resumedType && event.packageName !in excluded) {
                    prevPackage = event.packageName
                }
            }
            if (prevPackage.isEmpty()) return mapOf("package" to "", "name" to "")

            val appName = try {
                packageManager.getApplicationLabel(
                    packageManager.getApplicationInfo(prevPackage, 0)
                ).toString()
            } catch (_: PackageManager.NameNotFoundException) {
                ""
            }
            mapOf("package" to prevPackage, "name" to appName)
        } catch (_: Exception) {
            mapOf("package" to "", "name" to "")
        }
    }

    /// 홈 화면(런처) 앱 패키지 목록. 기기마다 런처가 다르므로 HOME 인텐트로 조회합니다.
    private fun homePackages(): Set<String> {
        val home = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME)
        return packageManager.queryIntentActivities(home, 0)
            .map { it.activityInfo.packageName }
            .toSet()
    }
}

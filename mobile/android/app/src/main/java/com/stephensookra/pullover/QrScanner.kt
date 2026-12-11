package com.stephensookra.pullover

import androidx.camera.core.CameraSelector
import androidx.camera.core.ExperimentalGetImage
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.google.mlkit.vision.barcode.BarcodeScannerOptions
import com.google.mlkit.vision.barcode.BarcodeScanning
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.common.InputImage

@androidx.annotation.OptIn(ExperimentalGetImage::class)
@Composable
fun QrScanner(onCode: (PairingQr) -> Unit, onError: (String) -> Unit, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val owner = LocalLifecycleOwner.current
    val code = rememberUpdatedState(onCode)
    val reportError = rememberUpdatedState(onError)
    // A TextureView preview, so the rounded card it sits in can clip it.
    val previewView = remember {
        PreviewView(context).apply { implementationMode = PreviewView.ImplementationMode.COMPATIBLE }
    }
    AndroidView(
        factory = { previewView },
        modifier = modifier.fillMaxWidth().height(240.dp)
            .semantics { contentDescription = "Camera preview for the dash QR" },
    )
    DisposableEffect(owner, previewView) {
        val executor = ContextCompat.getMainExecutor(context)
        val future = ProcessCameraProvider.getInstance(context)
        val scanner = BarcodeScanning.getClient(
            BarcodeScannerOptions.Builder().setBarcodeFormats(Barcode.FORMAT_QR_CODE).build(),
        )
        val preview = Preview.Builder().build().also { it.surfaceProvider = previewView.surfaceProvider }
        val analysis = ImageAnalysis.Builder()
            .setBackpressureStrategy(ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST).build()
        var provider: ProcessCameraProvider? = null
        var finished = false
        var disposed = false

        analysis.setAnalyzer(executor) { image ->
            val media = image.image
            if (media == null || finished || disposed) {
                image.close()
            } else {
                scanner.process(InputImage.fromMediaImage(media, image.imageInfo.rotationDegrees))
                    .addOnCompleteListener(executor) { task ->
                        image.close()
                        if (finished || disposed) return@addOnCompleteListener
                        if (!task.isSuccessful) {
                            reportError.value("Could not read the QR. You can enter the car address.")
                            return@addOnCompleteListener
                        }
                        for (barcode in task.result.orEmpty()) {
                            val raw = barcode.rawValue ?: continue
                            val read = runCatching { PairingQr.parse(raw) }
                            val pairing = read.getOrNull()
                            if (pairing != null) {
                                finished = true
                                code.value(pairing)
                                break
                            }
                            // The reason comes from the same rule as a typed address.
                            reportError.value(read.exceptionOrNull()?.message ?: PairingQr.NOT_A_CAR)
                        }
                    }
            }
        }
        future.addListener({
            if (!disposed) {
                try {
                    provider = future.get().also {
                        it.bindToLifecycle(owner, CameraSelector.DEFAULT_BACK_CAMERA, preview, analysis)
                    }
                } catch (_: Exception) {
                    reportError.value("Camera unavailable. Enter the car address to pair.")
                }
            }
        }, executor)

        onDispose {
            disposed = true
            analysis.clearAnalyzer()
            provider?.unbind(preview, analysis)
            scanner.close()
        }
    }
}

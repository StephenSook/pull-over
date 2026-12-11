import AVFoundation
import SwiftUI
import UIKit

/// Camera QR scanning for pairing. Falls back to a plain message when there
/// is no camera (Simulator) or the driver has not allowed it.
struct QRScanPanel: View {
    let onCode: (String) -> Void

    @State private var access: CameraAccess = .checking

    enum CameraAccess {
        case checking, allowed, denied, noCamera
    }

    var body: some View {
        Group {
            switch access {
            case .checking:
                ProgressView()
            case .allowed:
                QRScannerRepresentable(onCode: onCode)
                    .accessibilityLabel("Camera. Point it at the pairing code on the dash.")
            case .denied:
                message("Camera access is off. Allow it in iOS Settings, or type the address.", symbol: "camera.fill")
            case .noCamera:
                message("No camera here. Type the address.", symbol: "camera")
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .task { access = await Self.resolveAccess() }
    }

    private func message(_ text: String, symbol: String) -> some View {
        VStack(spacing: Space.s12) {
            Image(systemName: symbol)
                .font(.largeTitle)
                .accessibilityHidden(true)
            Text(text)
                .font(.poSmall)
                .multilineTextAlignment(.center)
                .minimumScaleFactor(0.7)
        }
        .padding(Space.s12)
    }

    private static func resolveAccess() async -> CameraAccess {
        guard AVCaptureDevice.default(for: .video) != nil else { return .noCamera }
        switch AVCaptureDevice.authorizationStatus(for: .video) {
        case .authorized:
            return .allowed
        case .notDetermined:
            return await AVCaptureDevice.requestAccess(for: .video) ? .allowed : .denied
        default:
            return .denied
        }
    }
}

private struct QRScannerRepresentable: UIViewControllerRepresentable {
    let onCode: (String) -> Void

    func makeUIViewController(context: Context) -> QRScannerController {
        let controller = QRScannerController()
        controller.onCode = onCode
        return controller
    }

    func updateUIViewController(_ controller: QRScannerController, context: Context) {
        controller.onCode = onCode
    }

    static func dismantleUIViewController(_ controller: QRScannerController, coordinator: ()) {
        controller.stopSession()
    }
}

final class QRScannerController: UIViewController, AVCaptureMetadataOutputObjectsDelegate {
    var onCode: ((String) -> Void)?

    /// AVCaptureSession is not Sendable; it is touched only from `sessionQueue`
    /// after setup.
    nonisolated(unsafe) private let captureSession = AVCaptureSession()
    private let sessionQueue = DispatchQueue(label: "com.stephensookra.pullover.qr")
    private var previewLayer: AVCaptureVideoPreviewLayer?
    private var lastCode: String?

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .black
        guard let device = AVCaptureDevice.default(for: .video),
              let input = try? AVCaptureDeviceInput(device: device),
              captureSession.canAddInput(input)
        else { return }
        captureSession.addInput(input)
        let output = AVCaptureMetadataOutput()
        guard captureSession.canAddOutput(output) else { return }
        captureSession.addOutput(output)
        output.setMetadataObjectsDelegate(self, queue: .main)
        output.metadataObjectTypes = [.qr]

        let layer = AVCaptureVideoPreviewLayer(session: captureSession)
        layer.videoGravity = .resizeAspectFill
        view.layer.addSublayer(layer)
        previewLayer = layer
        startSession()
    }

    override func viewDidLayoutSubviews() {
        super.viewDidLayoutSubviews()
        previewLayer?.frame = view.bounds
    }

    func startSession() {
        sessionQueue.async { [self] in
            if !captureSession.isRunning { captureSession.startRunning() }
        }
    }

    func stopSession() {
        sessionQueue.async { [self] in
            if captureSession.isRunning { captureSession.stopRunning() }
        }
    }

    nonisolated func metadataOutput(
        _ output: AVCaptureMetadataOutput,
        didOutput metadataObjects: [AVMetadataObject],
        from connection: AVCaptureConnection
    ) {
        let codes = metadataObjects.compactMap { ($0 as? AVMetadataMachineReadableCodeObject)?.stringValue }
        guard let code = codes.first else { return }
        // The delegate queue is the main queue.
        MainActor.assumeIsolated {
            guard code != lastCode else { return }
            lastCode = code
            onCode?(code)
        }
    }
}

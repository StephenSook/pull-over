import SwiftData
import SwiftUI

@main
struct PullOverApp: App {
    @State private var model = AppModel()

    var body: some Scene {
        WindowGroup {
            content
                .environment(model)
                .environment(model.session)
        }
        .modelContainer(model.container)
    }

    @ViewBuilder private var content: some View {
        #if DEBUG
        if let page = DebugLaunch.gallery {
            ActivityGallery(page: page)
        } else {
            RootView()
        }
        #else
        RootView()
        #endif
    }
}

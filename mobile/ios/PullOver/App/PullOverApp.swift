import SwiftData
import SwiftUI

@main
struct PullOverApp: App {
    @State private var model = AppModel()

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(model)
                .environment(model.session)
        }
        .modelContainer(model.container)
    }
}

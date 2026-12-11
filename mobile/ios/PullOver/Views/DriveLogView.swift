import PullOverCore
import SwiftData
import SwiftUI

struct DriveLogView: View {
    @Environment(\.modelContext) private var context
    @Environment(AppModel.self) private var model
    @Environment(DriveSession.self) private var session
    @Query(sort: \SirenEpisode.startedAt, order: .reverse) private var episodes: [SirenEpisode]
    @State private var confirmDeleteAll = false

    var body: some View {
        NavigationStack {
            Group {
                if episodes.isEmpty {
                    ContentUnavailableView(
                        "No sirens logged",
                        systemImage: "list.bullet.rectangle",
                        description: Text("Each siren during a drive is saved here, on this phone only.")
                    )
                } else {
                    List {
                        if let problem = model.logStoreProblem {
                            Text(problem).foregroundStyle(.red)
                        }
                        ForEach(episodes) { episode in
                            EpisodeRow(episode: episode)
                        }
                        .onDelete(perform: delete)
                    }
                }
            }
            .navigationTitle("Drive log")
            .toolbar {
                if !episodes.isEmpty {
                    ToolbarItem(placement: .topBarTrailing) {
                        Button("Delete all", role: .destructive) { confirmDeleteAll = true }
                    }
                }
            }
            .confirmationDialog("Delete every logged siren?", isPresented: $confirmDeleteAll, titleVisibility: .visible) {
                Button("Delete all", role: .destructive, action: deleteAll)
            }
            .sourceBanner(session.sourceLabel, note: session.sourceNote)
        }
    }

    private func delete(at offsets: IndexSet) {
        for index in offsets {
            context.delete(episodes[index])
        }
        try? context.save()
    }

    private func deleteAll() {
        for episode in episodes {
            context.delete(episode)
        }
        try? context.save()
    }
}

private struct EpisodeRow: View {
    let episode: SirenEpisode

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                Image(systemName: "light.beacon.max.fill")
                    .foregroundStyle(ToneStyle.color("alert"))
                    .accessibilityHidden(true)
                Text("Siren")
                    .font(.headline)
                if let pattern = SirenPattern(rawValue: episode.pattern), pattern != .none {
                    Text(Presenter.patternWord(pattern))
                        .font(.subheadline)
                        .foregroundStyle(.secondary)
                }
                Spacer()
                if let label = Presenter.sourceLabel(StateSource(rawValue: episode.source)) {
                    Text(label)
                        .font(.caption.bold())
                        .foregroundStyle(.black)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(ToneStyle.replayBackground, in: Capsule())
                }
            }
            HStack {
                Text(episode.startedAt, format: .dateTime.month(.abbreviated).day().hour().minute().second())
                Text(Presenter.duration(ms: episode.durationMs))
            }
            .font(.subheadline)
            Label(linkText, systemImage: episode.linkStayedLive ? "link" : "exclamationmark.triangle")
                .font(.subheadline)
                .foregroundStyle(episode.linkStayedLive ? Color.secondary : ToneStyle.color("caution"))
        }
        .padding(.vertical, 4)
        .accessibilityElement(children: .combine)
    }

    private var linkText: String {
        switch SirenEpisodeRecord.EndReason(storageValue: episode.endReason) {
        case .stateChanged(let state): "Link live. Ended: \(Presenter.stateWord(state).lowercased())"
        case .driveEnded: "Link live. Drive ended"
        case .linkLost: "Link lost during the siren"
        case .linkError: "Link error during the siren"
        case nil: episode.linkStayedLive ? "Link live" : "Link not live"
        }
    }
}

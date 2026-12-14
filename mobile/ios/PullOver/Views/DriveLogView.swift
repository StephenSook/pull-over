import PullOverCore
import SwiftData
import SwiftUI

/// Each siren during a drive, saved on this phone only.
struct DriveLogView: View {
    @Environment(\.modelContext) private var context
    @Environment(AppModel.self) private var model
    @Environment(DriveSession.self) private var session
    @Environment(\.colorScheme) private var scheme
    @Query(sort: \SirenEpisode.startedAt, order: .reverse) private var episodes: [SirenEpisode]
    @State private var confirmDeleteAll = false

    var body: some View {
        let theme = BrandTheme(scheme)
        List {
            BrandHeader(title: ["Drive log"], lede: "Each siren, saved on this phone only.") {
                if !episodes.isEmpty {
                    Button("Delete all") { confirmDeleteAll = true }
                        .font(.poBodyStrong)
                        .foregroundStyle(theme.text)
                        .frame(minHeight: Space.tap)
                        .buttonStyle(.borderless)
                }
            }
            .listRowInsets(EdgeInsets())
            .listRowBackground(Color.clear)
            .listRowSeparator(.hidden)
            .deleteDisabled(true)

            if let problem = model.logSaveProblem ?? model.logStoreProblem {
                NoticeBox(heading: "Log not saved") {
                    Text(problem)
                }
                .brandRow()
                .deleteDisabled(true)
            }

            if episodes.isEmpty && model.logSaveProblem == nil {
                NoticeBox(heading: "No sirens yet") {
                    Text("A siren during a drive shows up here.")
                }
                .brandRow()
                .deleteDisabled(true)
            } else {
                ForEach(episodes) { episode in
                    EpisodeCard(episode: episode)
                        .brandRow()
                }
                .onDelete(perform: delete)
            }
        }
        .listStyle(.plain)
        .scrollContentBackground(.hidden)
        .brandGround(statusStrip: true)
        .confirmationDialog("Delete every logged siren?", isPresented: $confirmDeleteAll, titleVisibility: .visible) {
            Button("Delete all", role: .destructive, action: deleteAll)
        }
        .sourceChips(session.sourceChips)
        .onChange(of: session.display.isLiveSiren) { _, isSiren in
            if isSiren { confirmDeleteAll = false }
        }
    }

    private func delete(at offsets: IndexSet) {
        for index in offsets {
            context.delete(episodes[index])
        }
        model.saveLog(context)
    }

    private func deleteAll() {
        for episode in episodes {
            context.delete(episode)
        }
        model.saveLog(context)
    }
}

private extension View {
    /// A list row with no system chrome, with room for the hard shadow.
    func brandRow() -> some View {
        listRowInsets(EdgeInsets(
            top: Space.s8, leading: Space.page,
            bottom: Space.s8 + HardShadow.rest.height, trailing: Space.page + HardShadow.rest.width
        ))
        .listRowBackground(Color.clear)
        .listRowSeparator(.hidden)
    }
}

private struct EpisodeCard: View {
    let episode: SirenEpisode

    var body: some View {
        PosterCard {
            WrapLayout(spacing: Space.s8, lineSpacing: Space.s8) {
                Text("Siren").cardHeading()
                if let pattern = SirenPattern(rawValue: episode.pattern), pattern != .none {
                    BrandChip(text: Presenter.patternWord(pattern))
                }
                if let label = SirenEpisodeRecord.storedSourceLabel(episode.source) {
                    BrandChip(text: label)
                }
            }
            FactRow(
                name: episode.startedAt.formatted(.dateTime.month(.abbreviated).day().hour().minute().second()),
                value: SirenEpisodeRecord.loggedLength(storedSource: episode.source, durationMs: episode.durationMs)
            )
            if showsLink {
                StatusPill(text: episode.linkStayedLive ? "Link live" : linkProblem, isOn: episode.linkStayedLive)
            }
            Text(endText)
                .font(.poSmall)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(spoken)
    }

    /// A replay has no link to a car: its rows show no link status.
    private var showsLink: Bool { SirenEpisodeRecord.showsLinkStatus(episode.source) }

    private var linkProblem: String {
        switch SirenEpisodeRecord.EndReason(storageValue: episode.endReason) {
        case .linkError: "Link error"
        default: "Link lost"
        }
    }

    private var endText: String {
        switch SirenEpisodeRecord.EndReason(storageValue: episode.endReason) {
        case .stateChanged(let state): "Then: \(Presenter.stateWord(state))."
        case .driveEnded: "The drive ended."
        case .linkLost: "The link was lost during the siren."
        case .linkError: "Bad data arrived during the siren."
        case nil where !showsLink: "The replay played this siren."
        case nil: episode.linkStayedLive ? "The link stayed live." : "The link did not stay live."
        }
    }

    private var spoken: String {
        var parts = ["Siren"]
        if let pattern = SirenPattern(rawValue: episode.pattern), pattern != .none {
            parts.append(Presenter.patternWord(pattern))
        }
        if let label = SirenEpisodeRecord.storedSourceLabel(episode.source) {
            parts.append("\(label), not live data")
        }
        parts.append(episode.startedAt.formatted(.dateTime.month(.abbreviated).day().hour().minute()))
        if showsLink { parts.append("lasted \(Presenter.duration(ms: episode.durationMs))") }
        if showsLink { parts.append(episode.linkStayedLive ? "Link live" : linkProblem) }
        parts.append(endText)
        return parts.joined(separator: ". ")
    }
}

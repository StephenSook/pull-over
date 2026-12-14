package com.stephensookra.pullover

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PresenterTest {
    private val siren = Protocol.state(sample)
    private fun frame(warning: Warning) = siren.copy(warning = warning, pattern = Pattern.none, trend = Trend.unknown)
    private fun screen(frame: StateFrame, memory: LinkMemory = LinkMemory(0, frameAtMs = 0), now: Long = 0) =
        Presenter.screen(DriveView(Link.STATE, frame, frame.source), memory, now)

    @Test fun everyStateHasItsFixedWordToneAndShape() {
        val expected = mapOf(
            Warning.LISTENING to Triple("LISTENING", Tone.CALM, StateShape.RING),
            Warning.SIREN to Triple("SIREN", Tone.ALERT, StateShape.ARROW_RIGHT),
            Warning.CLEARING to Triple("CLEARING", Tone.CAUTION, StateShape.FADE),
            Warning.INCONCLUSIVE to Triple("NOT SURE", Tone.CAUTION, StateShape.DIAMOND),
            Warning.NO_SOUND to Triple("NO SOUND", Tone.FAULT, StateShape.MUTE),
            Warning.HELD to Triple("HELD", Tone.FAULT, StateShape.HOLD),
            Warning.RESTARTING to Triple("RESTARTING", Tone.FAULT, StateShape.RESTART),
            Warning.STATE_DOWN to Triple("STATE SERVICE DOWN", Tone.FAULT, StateShape.DOWN),
        )
        assertEquals(Warning.entries.toSet(), expected.keys)
        for ((warning, want) in expected) {
            val view = screen(frame(warning))
            assertEquals(want, Triple(view.word, view.tone, view.shape))
            assertEquals(warning == Warning.SIREN, view.alert)
        }
    }

    @Test fun fixedLinesMatchTheDash() {
        assertEquals("No siren warning.", screen(frame(Warning.LISTENING)).line)
        assertEquals("Siren fading. Keep looking.", screen(frame(Warning.CLEARING)).line)
        assertEquals("The sound is not clear. Look around.", screen(frame(Warning.INCONCLUSIVE)).line)
        assertEquals("The mic hears nothing. No warnings now.", screen(frame(Warning.NO_SOUND)).line)
        assertEquals(
            "The listener is not answering. Last sound 8.4 s ago.",
            screen(frame(Warning.HELD).copy(ageMs = 8_400)).line,
        )
        assertEquals("The listener is coming back.", screen(frame(Warning.RESTARTING)).line)
        assertEquals("No warnings on this screen now.", screen(frame(Warning.STATE_DOWN)).line)
        assertEquals("Siren detected.", screen(frame(Warning.SIREN)).line)
        assertEquals("Wail. Getting closer.", screen(siren).line)
    }

    @Test fun theSpokenWarningKeyChangesWithThePatternAndTrendOnTheSameSide() {
        val first = screen(siren)
        val noPattern = screen(siren.copy(pattern = Pattern.none))
        val noTrend = screen(siren.copy(trend = Trend.unknown))
        assertFalse(noPattern.announcement.contains("Wail"))
        assertFalse(noTrend.announcement.contains("Getting closer"))
        assertFalse(first.key == noPattern.key)
        assertFalse(first.key == noTrend.key)
    }

    @Test fun arrowFollowsTheSideSettingAndNothingElse() {
        // Every pattern and trend gives the same arrow. Only the side setting turns it.
        for (pattern in Pattern.entries) for (trend in Trend.entries) {
            val right = screen(siren.copy(pattern = pattern, trend = trend, side = Side.right))
            val left = screen(siren.copy(pattern = pattern, trend = trend, side = Side.left))
            assertEquals(StateShape.ARROW_RIGHT, right.shape)
            assertEquals("PULL OVER RIGHT", right.action)
            assertEquals(StateShape.ARROW_LEFT, left.shape)
            assertEquals("PULL OVER LEFT", left.action)
        }
        assertNull(screen(frame(Warning.LISTENING)).action)
    }

    @Test fun nothingOnScreenClaimsADirection() {
        val words = Warning.entries.flatMap { warning ->
            Pattern.entries.flatMap { pattern ->
                Trend.entries.map { trend -> screen(siren.copy(warning = warning, pattern = pattern, trend = trend)) }
            }
        }.flatMap { listOfNotNull(it.word, it.line, it.recall) + it.notices + it.facts.map(Fact::name) }
        for (text in words) {
            for (banned in listOf("behind", "ahead", "from the", "bearing", "direction", "coming from")) {
                assertFalse("$text names a direction", text.lowercase().contains(banned))
            }
        }
    }

    @Test fun replayAndMixedAreLabelledOnEveryScreen() {
        assertEquals(emptyList<String>(), Presenter.labels(Source.LIVE))
        assertEquals(listOf("REPLAY"), Presenter.labels(Source.REPLAY))
        assertEquals(listOf("MIXED, song mixed in software"), Presenter.labels(Source.MIXED))
        assertEquals(listOf("REPLAY, song mixed in software"), Presenter.labels(Source.REPLAY, recordedMixed = true))
        assertEquals(
            listOf("REPLAY", "PLACEHOLDER, not a QNX run"), Presenter.labels(Source.REPLAY, placeholder = true),
        )
        val memory = LinkMemory(0)
        for (link in listOf(Link.CONNECTING, Link.LOST, Link.ERROR)) {
            val view = Presenter.screen(DriveView(link, null, Source.MIXED), memory, 2_000)
            assertEquals(listOf("MIXED, song mixed in software"), view.labels)
        }
        assertEquals(listOf("REPLAY"), screen(siren.copy(source = Source.REPLAY)).labels)
    }

    @Test fun aStateWithNoInputSelectedSaysNoInput() {
        // source NONE: the car has no input selected. The words are "No input", never the raw value.
        assertEquals(listOf("No input"), Presenter.labels(Source.NONE))
        assertEquals("No input", Presenter.sourceWord(Source.NONE))
        assertNull(Presenter.sourceWord(Source.LIVE))
        assertEquals("REPLAY" to "MIXED", Presenter.sourceWord(Source.REPLAY) to Presenter.sourceWord(Source.MIXED))
        val memory = LinkMemory(0, frameAtMs = 0)
        for (warning in Warning.entries) {
            val view = Presenter.screen(DriveView(Link.STATE, frame(warning).copy(source = Source.NONE), Source.NONE), memory, 0)
            assertEquals(warning.name, listOf("No input"), view.labels)
            // The label never replaces the state: the word and its line are the same as with a live source.
            val live = Presenter.screen(DriveView(Link.STATE, frame(warning), Source.LIVE), memory, 0)
            assertEquals(warning.name, live.word to live.line, view.word to view.line)
        }
        assertEquals(
            NotificationWords("NO SOUND", "Watch the dash. The mic hears nothing. No warnings now.", "No input"),
            Presenter.notification(DriveView(Link.STATE, frame(Warning.NO_SOUND).copy(source = Source.NONE), Source.NONE)),
        )
        // The drive log keeps the same words.
        assertEquals("No input", Presenter.logSource(Source.NONE))
        assertEquals(listOf("No input"), Presenter.logLabels(Presenter.logSource(Source.NONE)))
    }

    @Test fun aRecordedQnxRunNamesItsRecordingOnEveryScreenAndInTheLog() {
        val name = "Recorded QNX run: wow-siren-under-music"
        assertEquals(name, Presenter.recordedLabel("wow-siren-under-music.jsonl"))
        // A hand-made placeholder is not a recorded run and never gets this label.
        assertNull(Presenter.recordedLabel("PLACEHOLDER-not-a-real-run.jsonl"))
        // The REPLAY label stays on every frame. The recording's name comes after it.
        assertEquals(listOf("REPLAY", name), Presenter.labels(Source.REPLAY, recording = name))
        assertEquals(
            listOf("REPLAY, song mixed in software", name),
            Presenter.labels(Source.REPLAY, recordedMixed = true, recording = name),
        )
        val memory = LinkMemory(0, frameAtMs = 0)
        for (warning in Warning.entries) {
            val view = Presenter.screen(
                DriveView(Link.STATE, frame(warning).copy(source = Source.REPLAY), Source.REPLAY), memory, 0, recording = name,
            )
            assertEquals(warning.name, listOf("REPLAY", name), view.labels)
        }
        for (link in listOf(Link.CONNECTING, Link.LOST, Link.ERROR)) {
            assertEquals(listOf("REPLAY", name), Presenter.screen(DriveView(link, null, Source.REPLAY), memory, 2_000, recording = name).labels)
        }
        // The drive log keeps the same labels the screen showed.
        val saved = Presenter.logSource(Source.REPLAY, recordedMixed = true, recording = name)
        assertEquals("REPLAY, song mixed in software; $name", saved)
        assertEquals(listOf("REPLAY, song mixed in software", name), Presenter.logLabels(saved))
        // The detail line says where the run was made and that its sound was recorded.
        assertEquals(
            "QNX 8.0 guest in QEMU on a Mac. A recorded clip was played into the guest, not a live microphone.",
            Presenter.RECORDED_DETAIL,
        )
    }

    @Test fun noticesRideOnTheStateAndNeverReplaceIt() {
        val view = screen(frame(Warning.LISTENING).copy(ai = Ai.OFFLINE, reference = Reference.LOST))
        assertEquals("LISTENING", view.word)
        assertEquals(
            listOf("AI check offline. The audio detector runs without it", "Stereo reference lost. Using unfiltered input"),
            view.notices,
        )
        assertEquals(emptyList<String>(), screen(frame(Warning.LISTENING).copy(ai = Ai.OFF)).notices)
        assertEquals(
            listOf(Fact("Sound age", "64 ms"), Fact("AI check", "ON"), Fact("Stereo ref", "OK")),
            screen(siren).facts,
        )
    }

    @Test fun linkScreensSayThePhoneCanNotWarnAndPointAtTheDash() {
        val lost = Presenter.screen(DriveView(Link.LOST), LinkMemory(1_000), 3_200)
        assertEquals("LINK LOST", lost.word)
        assertEquals("No data for 2.2 s. This screen can not warn you now.", lost.line)
        assertEquals("Watch the dash", lost.reminder)
        assertEquals(Triple(Tone.LINK, StateShape.UNLINK, false), Triple(lost.tone, lost.shape, lost.alert))
        val error = Presenter.screen(DriveView(Link.ERROR), LinkMemory(1_000), 3_200)
        assertEquals("LINK ERROR", error.word)
        assertEquals("Bad data from the car. This screen can not warn you now.", error.line)
        assertEquals("Watch the dash", error.reminder)
        val connecting = Presenter.screen(DriveView(Link.CONNECTING), LinkMemory(0), 0)
        assertEquals(Triple("CONNECTING", "Looking for the car.", StateShape.DOTS),
            Triple(connecting.word, connecting.line, connecting.shape))
        assertNull(connecting.reminder)
    }

    @Test fun aLostLinkRecallsOnlyAnAlertAndAlwaysWithItsAge() {
        val tracker = StateLink(0)
        tracker.state(siren, 100)
        tracker.heartbeat(600)
        tracker.expire(2_100)
        val lost = Presenter.screen(tracker.view, tracker.memory, 9_000)
        assertEquals("Last heard: SIREN, 8.4 s ago.", lost.recall)
        assertEquals("No data for 8.4 s. This screen can not warn you now.", lost.line)

        val calm = StateLink(0)
        calm.state(frame(Warning.LISTENING), 100)
        calm.expire(1_600)
        // A stale LISTENING is never shown: it could read as "all clear".
        assertNull(Presenter.screen(calm.view, calm.memory, 5_000).recall)

        val broken = StateLink(0)
        broken.state(frame(Warning.CLEARING), 100)
        broken.error(400)
        assertEquals("Last heard: CLEARING, 1.9 s ago.", Presenter.screen(broken.view, broken.memory, 2_000).recall)
    }

    @Test fun aClosedStreamShowsConnectingWithTheLastHeardAlertAndItsAge() {
        val tracker = StateLink(0)
        tracker.opened(0)
        tracker.state(siren, 1_000)
        tracker.closed(1_400)
        val closed = Presenter.screen(tracker.view, tracker.memory, 3_000)
        // Never SIREN: the phone does not know. It says what it last heard and how long ago.
        assertEquals(Triple("CONNECTING", "CONNECTING", false), Triple(closed.key, closed.word, closed.alert))
        assertEquals("Last heard: SIREN, 2.0 s ago.", closed.recall)
        // A new stream that has given only heartbeats still does not know the state.
        tracker.opened(3_100)
        tracker.heartbeat(3_200)
        val waiting = Presenter.screen(tracker.view, tracker.memory, 3_500)
        assertEquals("CONNECTING", waiting.word)
        assertEquals("Last heard: SIREN, 2.5 s ago.", waiting.recall)

        // Before any state, and after a calm state, there is nothing to recall.
        val fresh = StateLink(0)
        fresh.opened(0)
        assertNull(Presenter.screen(fresh.view, fresh.memory, 900).recall)
        val calm = StateLink(0)
        calm.opened(0)
        calm.state(frame(Warning.LISTENING), 100)
        calm.closed(300)
        assertEquals("CONNECTING", Presenter.screen(calm.view, calm.memory, 500).word)
        assertNull(Presenter.screen(calm.view, calm.memory, 500).recall)
    }

    @Test fun serviceStatesShowTheStateBeforeWithItsAge() {
        val tracker = StateLink(0)
        tracker.state(siren, 1_000)
        tracker.state(frame(Warning.RESTARTING).copy(sequence = siren.sequence + 1), 1_200)
        assertEquals("Last state: SIREN, 2.8 s ago.", Presenter.screen(tracker.view, tracker.memory, 3_800).recall)
        val fresh = StateLink(0)
        fresh.state(frame(Warning.STATE_DOWN), 100)
        assertEquals("Last state not known.", Presenter.screen(fresh.view, fresh.memory, 200).recall)
    }

    @Test fun aNewStreamHeartbeatResetsSilenceButNotTheAgeOfTheAlert() {
        val tracker = StateLink(0)
        tracker.state(siren, 100)
        tracker.closed(200)
        tracker.opened(300)
        tracker.heartbeat(1_000)
        val lost = Presenter.screen(tracker.expire(2_500), tracker.memory, 2_500)
        assertEquals("Last heard: SIREN, 2.4 s ago.", lost.recall)
        assertEquals("No data for 1.5 s. This screen can not warn you now.", lost.line)
    }

    @Test fun aRecallNamesItsSourceWhenTheCurrentSourceIsDifferent() {
        for (source in listOf(Source.REPLAY, Source.MIXED, Source.LIVE)) {
            val tracker = StateLink(0)
            tracker.state(siren.copy(source = source), 100)
            val down = frame(Warning.STATE_DOWN).copy(sequence = siren.sequence + 1, source = Source.NONE)
            val screen = Presenter.screen(tracker.state(down, 200), tracker.memory, 300)
            assertEquals(listOf("No input"), screen.labels)
            assertTrue(screen.recall.orEmpty().contains(source.name))
            assertTrue(screen.announcement.contains(source.name))
        }
    }

    @Test fun aRecallKeepsItsSourceLabelOnRestartingStateDownAndLinkLost() {
        for ((source, label) in listOf(Source.REPLAY to "REPLAY", Source.MIXED to "MIXED, song mixed in software")) {
            val tracker = StateLink(0)
            val heard = siren.copy(source = source)
            tracker.state(heard, 1_000)
            tracker.state(heard.copy(sequence = 1043, warning = Warning.RESTARTING), 1_200)
            val restarting = Presenter.screen(tracker.view, tracker.memory, 3_800)
            assertEquals("Last state: SIREN, 2.8 s ago.", restarting.recall)
            assertEquals(listOf(label), restarting.labels)

            val down = heard.copy(sequence = 1044, warning = Warning.STATE_DOWN)
            tracker.state(down, 2_000)
            val stateDown = Presenter.screen(tracker.view, tracker.memory, 3_800)
            assertEquals("STATE SERVICE DOWN", stateDown.word)
            assertEquals("Last state: SIREN, 2.8 s ago.", stateDown.recall)
            assertEquals(listOf(label), stateDown.labels)

            // Silence: the label stays, and a down state is not recalled as if it were an alert.
            tracker.expire(3_500)
            val lost = Presenter.screen(tracker.view, tracker.memory, 3_800)
            assertEquals("LINK LOST", lost.word)
            assertNull(lost.recall)
            assertEquals(listOf(label), lost.labels)

            // The link comes back on the same stream, or with a resend: the recall is still there.
            tracker.heartbeat(4_000)
            assertEquals("Last state: SIREN, 3.2 s ago.", Presenter.screen(tracker.view, tracker.memory, 4_200).recall)
            tracker.closed(4_300)
            tracker.expire(6_000)
            tracker.state(down, 6_100)
            val back = Presenter.screen(tracker.view, tracker.memory, 6_200)
            assertEquals("Last state: SIREN, 5.2 s ago.", back.recall)
            assertEquals(listOf(label), back.labels)

            val alert = StateLink(0)
            alert.state(heard, 100)
            alert.expire(1_600)
            val silent = Presenter.screen(alert.view, alert.memory, 2_100)
            assertEquals("Last heard: SIREN, 2.0 s ago.", silent.recall)
            assertEquals(listOf(label), silent.labels)
            assertEquals("No data for 2.0 s. This screen can not warn you now.", silent.line)
        }
    }

    @Test fun noScreenOrNotificationShowsARawStateName() {
        val raw = listOf("INCONCLUSIVE", "STATE_DOWN", "NO_SOUND", "LINK_LOST", "LINK_ERROR")
        val shown = mutableListOf<String>()
        for (warning in Warning.entries) {
            for (before in Warning.entries) {
                val recall = Recall(before, 0, Source.LIVE)
                val memory = LinkMemory(0, lastKnown = recall, lastAlert = recall, frameAtMs = 0)
                val views = listOf(DriveView(Link.STATE, frame(warning)), DriveView(Link.LOST), DriveView(Link.ERROR))
                for (view in views) {
                    val screen = Presenter.screen(view, memory, 500)
                    shown += listOfNotNull(screen.word, screen.action, screen.line, screen.recall, screen.reminder)
                    shown += screen.notices + screen.labels + screen.announcement
                    val words = Presenter.notification(view)
                    shown += listOfNotNull(words.title, words.text, words.label)
                }
            }
        }
        for (text in shown) for (name in raw) assertFalse(text, text.contains(name))
        assertTrue(shown.contains("NOT SURE"))
        assertTrue(shown.contains("STATE SERVICE DOWN"))
        assertTrue(shown.contains("Last state: NOT SURE, 500 ms ago."))
    }

    @Test fun aDriveLogEntryFromPlaceholderDataKeepsTheWordPlaceholder() {
        val saved = Presenter.logSource(Source.REPLAY, placeholder = true)
        assertEquals("REPLAY; PLACEHOLDER, not a QNX run", saved)
        assertTrue(saved.contains("PLACEHOLDER"))
        assertEquals(listOf("REPLAY", Presenter.PLACEHOLDER_LABEL), Presenter.logLabels(saved))
        // The log shows the same labels the screen showed while the siren was heard.
        for (source in Source.entries) for (placeholder in listOf(false, true)) for (mixed in listOf(false, true)) {
            val entry = Presenter.logSource(source, placeholder, mixed)
            val onScreen = Presenter.labels(source, placeholder, mixed)
            assertEquals(onScreen.ifEmpty { listOf("LIVE") }, Presenter.logLabels(entry))
            assertEquals(placeholder, entry.contains("PLACEHOLDER"))
        }
        assertEquals("LIVE", Presenter.logSource(Source.LIVE))
        assertEquals("REPLAY", Presenter.logSource(Source.REPLAY))
        assertEquals("REPLAY, song mixed in software", Presenter.logSource(Source.REPLAY, recordedMixed = true))
        assertEquals("MIXED, song mixed in software", Presenter.logSource(Source.MIXED))
        // Entries saved before this rule hold one bare word and still read as one chip.
        for (old in listOf("LIVE", "REPLAY", "MIXED")) assertEquals(listOf(old), Presenter.logLabels(old))
    }

    @Test fun agesUseOneFormat() {
        assertEquals("0 ms", Presenter.age(-5))
        assertEquals("590 ms", Presenter.age(590))
        assertEquals("1.0 s", Presenter.age(1_000))
        assertEquals("8.4 s", Presenter.age(8_449))
        assertEquals("10.0 s", Presenter.age(9_960))
        assertEquals("42 s", Presenter.age(42_900))
        assertEquals("2 min 5 s", Presenter.age(125_000))
    }

    @Test fun theOngoingNotificationNamesTheStateWithoutAnAge() {
        assertEquals(
            NotificationWords("SIREN", "PULL OVER RIGHT. Watch the dash.", null),
            Presenter.notification(DriveView(Link.STATE, siren, Source.LIVE)),
        )
        assertEquals(
            NotificationWords("LISTENING", "No siren warning.", "REPLAY"),
            Presenter.notification(DriveView(Link.STATE, frame(Warning.LISTENING), Source.REPLAY)),
        )
        assertEquals(
            NotificationWords("LINK LOST", "Watch the dash. This phone can not warn you now.", null),
            Presenter.notification(DriveView(Link.LOST)),
        )
        assertEquals(
            NotificationWords("LINK ERROR", "Watch the dash. Bad data from the car.", "MIXED"),
            Presenter.notification(DriveView(Link.ERROR, null, Source.MIXED)),
        )
        for (warning in Warning.entries) {
            val words = Presenter.notification(DriveView(Link.STATE, frame(warning).copy(ageMs = 8_400)))
            assertEquals(Presenter.word(warning), words.title)
            assertFalse("${words.text} carries an age", Regex("[0-9]").containsMatchIn(words.text))
        }
    }

    @Test fun aNotificationThatCanNotWarnStartsWithWatchTheDash() {
        val canNotWarn = listOf(Warning.NO_SOUND, Warning.HELD, Warning.RESTARTING, Warning.STATE_DOWN)
            .map { DriveView(Link.STATE, frame(it)) } + DriveView(Link.LOST) + DriveView(Link.ERROR)
        for (view in canNotWarn) {
            val words = Presenter.notification(view)
            assertTrue("${words.title}: ${words.text}", words.text.startsWith("Watch the dash."))
        }
    }

    @Test fun oneAnnouncementCarriesTheWordTheActionAndTheLabels() {
        val view = Presenter.screen(
            DriveView(Link.STATE, siren.copy(source = Source.REPLAY), Source.REPLAY),
            LinkMemory(0, frameAtMs = 0), 0, placeholder = true,
        )
        assertEquals(
            "SIREN. PULL OVER RIGHT. Wail. Getting closer. REPLAY. PLACEHOLDER, not a QNX run.",
            view.announcement,
        )
    }

    @Test fun theAlertFrameStaysUnderThreeFlashesPerSecond() {
        val flashesPerSecond = 1_000.0 / Presenter.ALERT_STEP_MS
        assertTrue(flashesPerSecond <= Presenter.MAX_FLASHES_PER_SECOND)
        assertEquals(1.0, flashesPerSecond, 0.0)
    }

    @Test fun fixedStringsUsePlainPunctuationAndTheRequiredWords() {
        val all = Warning.entries.map { screen(frame(it).copy(ai = Ai.OFFLINE, reference = Reference.LOST)) }
            .flatMap { listOfNotNull(it.word, it.action, it.line, it.recall, it.reminder) + it.notices + it.labels } +
            listOf(
                Presenter.PROTOTYPE_LINE, Presenter.PROTOTYPE_LONG, Presenter.OPEN_TO_READ, Presenter.SETTINGS_NEED_CODE,
                Presenter.CODE_NOT_ACCEPTED, Presenter.NO_CODE_ON_CAR, PairingQr.NOT_A_CAR, PairingQr.BAD_CODE,
                Presenter.PLACEHOLDER_LABEL, Presenter.CAN_NOT_WARN, Presenter.WATCH_THE_DASH,
            )
        for (text in all) {
            for (banned in "\u2014\u2013\u2018\u2019\u201c\u201d") assertFalse(text, text.contains(banned))
        }
        assertTrue(Presenter.PROTOTYPE_LINE.contains("Advisory, not a safety system"))
        assertTrue(Presenter.PROTOTYPE_LONG.contains("Prototype, not for real-world use"))
        assertEquals("Pair with the code on the car screen to change settings.", Presenter.SETTINGS_NEED_CODE)
    }

    @Test fun theTwelveShapesAreAllDrawn() {
        assertEquals(12, StateShape.entries.size)
        for (shape in StateShape.entries) assertTrue(shape.name, StateShapes.parts(shape).isNotEmpty())
        // One arrow, mirrored for left: the same parts, so the two sides can never differ in meaning.
        assertEquals(StateShapes.parts(StateShape.ARROW_RIGHT), StateShapes.parts(StateShape.ARROW_LEFT))
        assertEquals(listOf(ShapePart.Line("M4 38h50V12l42 38-42 38V62H4z")), StateShapes.parts(StateShape.ARROW_RIGHT))
        assertTrue(StateShapes.mirrored(StateShape.ARROW_LEFT))
        assertEquals(listOf(StateShape.ARROW_LEFT), StateShape.entries.filter(StateShapes::mirrored))
    }

    @Test fun aReplayKeepsTheSourceItWasRecordedWith() {
        val mixed = Protocol.replay("{\"t_ms\":0," + sample.replace("\"LIVE\"", "\"MIXED\"").trim().drop(1))
        assertEquals(Source.MIXED, mixed.recorded)
        assertEquals(Source.REPLAY, mixed.frame.source)
    }
}

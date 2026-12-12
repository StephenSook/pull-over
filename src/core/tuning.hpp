#pragma once

#include "core/audio.hpp"

namespace po::core::tuning {

inline constexpr double kBandLowHz = 500;        // Leave room below the lowest expected tone.
inline constexpr double kBandHighHz = 1800;      // Leave room above the highest expected tone.
inline constexpr double kMinLevelDbfs = -42;     // Reject very quiet tones and cancellation residue.
inline constexpr double kLevelFloorDbfs = -120;  // Keep zero-input readings finite for logs.
inline constexpr double kMinBandFraction = 0.10; // Reject tones buried under out-of-band energy.
inline constexpr double kMinPeakFraction = 0.60; // Favor one tone over chords and noise.
inline constexpr std::size_t kPeakRadiusBins = 2; // Include Hann lobes and small sweep drift.
inline constexpr double kHarmonicRadiusHz = 90;  // Allow twice the fundamental's sweep drift.
inline constexpr double kMinHarmonicRatio = 0.03; // Count a weak second harmonic as a bonus.
inline constexpr double kHarmonicBonus = 0.08;    // Add confidence without deciding candidacy.

inline constexpr std::size_t kSweepSlices = 4;   // Four 16 ms views within one 64 ms block.
inline constexpr double kMinSliceFraction = 0.64; // Support a wider chirp in the shorter FFT.
inline constexpr double kYelpBroadBins = 4;       // A stationary Hann peak occupies about two bins.
inline constexpr double kSliceStepHz = 65;       // Ignore slice drift near one 62.5 Hz FFT bin.
inline constexpr double kYelpSpanHz = 145;       // Require material movement within one block.
inline constexpr std::size_t kYelpSteps = 2;      // Separate a sweep from one abrupt tone switch.
inline constexpr std::size_t kYelpRecentBlocks = 3; // Bridge the narrow part at a yelp turn.

// Keep six seconds so a slow sweep can finish a full cycle in fixed storage.
inline constexpr std::size_t kHistoryBlocks = (6 * kSampleRate + kBlockSamples - 1) / kBlockSamples;
inline constexpr std::size_t kWailTrendBlocks = 4; // Decide provisionally before a full cycle.
inline constexpr double kWailTrendHz = 24;        // Require more than a bin of movement.
inline constexpr double kWailStepHz = 95;         // Allow slow sweeps and reject large jumps.
inline constexpr double kWailTurnHz = 125;        // Confirm a turn after enough reverse motion.
inline constexpr std::size_t kWailHalfMinBlocks = 22; // About 1.5 s, with block tolerance.
inline constexpr std::size_t kWailHalfMaxBlocks = 49; // About 3 s, with block tolerance.
inline constexpr double kHiLoToleranceHz = 55;    // Measure dwell despite FFT peak drift.
inline constexpr double kHiLoSeparationHz = 145;  // Require two distinct plateaus.
inline constexpr std::size_t kHiLoMinDwell = 7;   // About 0.5 s, allowing a mixed block.
inline constexpr std::size_t kHiLoMaxDwell = 17;  // About 1 s, with block tolerance.
inline constexpr std::size_t kHiLoConfirm = 3;    // Establish the new tone after a jump.

inline constexpr std::size_t kDefaultTaps = 256; // 16 ms of reference history covers short delay.
inline constexpr std::size_t kMaxTaps = 1024;     // Bound work and storage to one block of taps.
inline constexpr double kDefaultStep = 0.60;     // Adapt quickly to a new stereo signal.
inline constexpr double kMaxStep = 1.0;          // Bound adaptation for normalized PCM.
// The NLMS step is divided by the reference's energy over the taps plus this power per tap
// (-60 dBFS, the level of kSongPlayingDbfs below which a song is not tracked). A floor far
// below that (it was 1e-8 in all) let the first samples of a song after silence, or after
// any restart of the history, move the taps by tens per sample: the filter then put the
// song back into the residual 20 to 70 dB louder than the microphone, for many blocks.
inline constexpr double kNlmsFloorPower = 1e-6;
inline constexpr std::uint64_t kRefGraceBlocks = 2; // Tolerate two misses before reporting LOST.

// Taps held while a siren plays: a fast filter fed a song fits part of a siren with the
// song's own samples and puts song back into the residual (ml/DATA-CARD.md amendment 3).
inline constexpr double kHeldStep = 0.05;         // Step while held: slow enough not to fit a siren.
inline constexpr double kHeldQuieter = 100;       // No step while held when the song is 20 dB under
                                                  // what is left.
inline constexpr std::size_t kTapHoldBlocks = 8;  // Keep holding through a siren's dropouts.
inline constexpr double kExplainedHz = 90;        // A residual peak this close to a siren-like
                                                  // reference peak is the song leaking through.

// Song delay beyond the taps' reach (a song played through the air): DelayFinder.
inline constexpr std::size_t kDelayHop = 32;      // Samples per loudness-trace value (2 ms).
inline constexpr std::size_t kDelayWindow = 1024; // Trace values compared (about 2 s).
inline constexpr std::size_t kDelayLags = 1024;   // Lags searched (up to about 2 s).
inline constexpr std::size_t kDelayLagsPerBlock = 32; // Search work spread over 32 blocks.
inline constexpr std::size_t kDelaySearchBlocks = 32; // A new search every 32 blocks (about 2 s).
inline constexpr double kDelayMinScore = 0.3;     // Correlation the best lag must reach.
inline constexpr double kDelayClearScore = 0.1;   // ...and its lead over every lag away from it.
inline constexpr std::size_t kDelayAwayHops = 8;  // "Away": more than 8 trace values (16 ms) off.
inline constexpr std::size_t kDelayAgreeHops = 2; // Two searches agree within 2 values (4 ms).
inline constexpr std::size_t kNlmsLead = 96;      // Put the found delay 96 taps into the filter.
inline constexpr std::size_t kRefRingSamples = 36 * kBlockSamples; // Lags plus a block and taps.
static_assert(kRefRingSamples % kBlockSamples == 0);

// The song in the microphone: how much of it the filter removes, tracked over blocks with no
// siren on the residual. The raise window and the classifier's lower bar are for a siren
// under a song, so they count only while the song is being removed (none playing in the
// cabin, or not found yet: the rules for no stereo apply).
inline constexpr double kSongRemovedDb = 6;       // Removed: the residual this far under the mic.
inline constexpr double kSongRemovedAlpha = 0.125; // Tracking weight per block (about 0.5 s).
inline constexpr double kSongPlayingDbfs = -60;   // A quieter reference block is not tracked.
// Heard: on a block with no siren, the correlation between the microphone and the song the
// filter predicts is above this. At or below it the microphone does not hear the song (the
// speaker went quiet while the stereo still writes) and the measure starts over.
inline constexpr double kSongHeardCorrelation = 0.1;
// ...unless the microphone is this much louder (power ratio, 6 dB) than the song it last
// showed: a song under a louder sound could not show in the correlation, so such a block is
// no evidence either way. It still counts in the measure, which then falls, but it does not
// start over.
inline constexpr double kSongDrownedRatio = 3.981;

inline constexpr std::size_t kWarmupBlocks = 8;   // Fill enough history for the first alert decision.
inline constexpr std::size_t kRaiseBlocks = 6;    // Reject brief transients.
inline constexpr std::size_t kRaiseWindowBlocks = 8; // ...counted within the last 8 blocks.
inline constexpr std::size_t kFastRaiseBlocks = 3; // Reduce delay when the hint and residual agree.
inline constexpr std::size_t kClearBlocks = 16;   // Ride through brief dropouts; CLEARING shows 8 blocks after the hold.
inline constexpr std::size_t kHoldBlocks = 8;    // SIREN and CLEARING each show 512 ms before the next change: at most 2 changes a second.
inline constexpr std::size_t kSilentBlocks = 16;  // About one second of exact digital silence.
inline constexpr std::uint64_t kNoBlockPeriods = 3; // Treat a 192 ms gap as unavailable input.

// The trend (src/core/trend.hpp): is the siren getting louder or quieter while a warning is up?
// It reads only siren blocks' band level and pitch, and only after step() has decided. A
// horn and a microphone are louder at some pitches than others, and a wail sweeps its pitch,
// so the level is compared only between blocks at the same pitch.
inline constexpr std::size_t kTrendWindowBlocks = 64; // Siren blocks kept and compared.
inline constexpr std::size_t kTrendMinSamples = 16;   // Siren blocks in the window before any word.
inline constexpr std::size_t kTrendMinPairs = 24;     // ...and same-pitch pairs among them.
inline constexpr std::size_t kTrendMinGapBlocks = 4;  // A pair is at least this many blocks apart.
inline constexpr double kTrendPitchMatch = 0.03;      // Same pitch: within 3 % (log2 0.0426).
inline constexpr double kTrendEnterDb = 3.0;          // Fitted change over the window to say closer
                                                      // (rise) or passing (fall).
inline constexpr double kTrendSteadyDb = 1.5;         // Under this change it says steady.
inline constexpr std::size_t kTrendDwellBlocks = 8;   // A new word holds this many blocks first.
// Which trend words the listener publishes when PO_TREND is not set. Each stays off until its
// own part of the pre-registered test passes (docs/PREREG-AMENDMENT-2026-12-12-trend.md); a word
// that is off is published as unknown, and the dash shows nothing for it.
inline constexpr bool kTrendShowCloser = false;
inline constexpr bool kTrendShowPassing = false;
inline constexpr bool kTrendShowSteady = false;

} // namespace po::core::tuning

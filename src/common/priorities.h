// Every scheduling priority in Pull Over, in one place. docs/PRIORITIES.md must match these
// constants and a `sudo -n pidin` capture of the running system.
#pragma once

#include <cstdlib>
#include <cstring>

namespace po::prio {

// The warning path, above 63, the highest priority an ordinary user may take (QNX's
// unprivileged maximum), so no user process can hold it back. Each sets its priority while
// still root and keeps the PRIORITY ability only up to its own level (drop_privileges).
inline constexpr int kMic = 70;        // Takes the 64 ms block before anything else can delay it.
inline constexpr int kListener = 69;   // Decides the warning from each block.
inline constexpr int kPullover = 68;   // Holds the state the screens read; never above the decider.
inline constexpr int kUnprivilegedMax = 63;

// Supporting work, below the warning path.
inline constexpr int kMicNet = 40;     // Mic's network reader: fills the jitter buffer only.
inline constexpr int kMicLoad = 15;    // Mic's WAV loader: file reads and allocation, off the timer thread.
inline constexpr int kBridge = 35;     // HTTP state stream to the dash and phones.
inline constexpr int kFloodgen = 30;   // Fixed CPU load for the PREREG ablation.
inline constexpr int kClassifier = 20; // The AI helper: may lower a threshold, never decides.
inline constexpr int kTunes = 12;      // The stereo: allowed to starve, die or stall.
inline constexpr int kTunesNet = 11;   // The stereo's own PCM sender to the host sink.

// PULLOVER_FLAT=1 (PREREG condition FLAT): every process runs at this one priority.
inline constexpr int kFlat = 10;

inline bool flat() noexcept {
  const char* v = std::getenv("PULLOVER_FLAT");
  return v != nullptr && std::strcmp(v, "1") == 0;
}

// The priority a process should use: its designed value, or kFlat under PULLOVER_FLAT=1.
inline int pick(int designed) noexcept { return flat() ? kFlat : designed; }

// Whether the listener's channel gets _NTO_CHF_FIXED_PRIORITY. Off under FLAT, and off under
// PULLOVER_NOFIXED=1 (the PREREG flag-only condition: designed priorities, flag removed).
inline bool fixed_channel() noexcept {
  const char* v = std::getenv("PULLOVER_NOFIXED");
  return !flat() && !(v != nullptr && std::strcmp(v, "1") == 0);
}

} // namespace po::prio

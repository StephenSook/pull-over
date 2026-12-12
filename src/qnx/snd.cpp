#include "qnx/snd.hpp"

#include <cerrno>
#include <cstring>

// The ALSA header comes with the SDP's sound packages (qnx-env/install-sound.sh). A build
// without them still compiles: every open() then returns ENOENT, as in a boot image without
// libasound, and no other program changes.
#if __has_include(<alsa/asoundlib.h>)
#include <alsa/asoundlib.h>
#include <dlfcn.h>
#include <mutex>
#define PO_HAVE_ALSA 1
#else
#define PO_HAVE_ALSA 0
#endif

namespace po::qnx {

#if PO_HAVE_ALSA
namespace {

// The libasound calls we use, found by name in the library at run time.
struct Api {
  decltype(&snd_pcm_open) open;
  decltype(&snd_pcm_set_params) set_params;
  decltype(&snd_pcm_readi) readi;
  decltype(&snd_pcm_writei) writei;
  decltype(&snd_pcm_wait) wait;
  decltype(&snd_pcm_recover) recover;
  decltype(&snd_pcm_close) close;
  decltype(&snd_strerror) strerror;
};

Api g_api{};
int g_load = -1;  // -1 not tried, 0 loaded, else the errno value
std::once_flag g_once;

template <typename F>
bool find(void* lib, const char* name, F& out) noexcept {
  out = reinterpret_cast<F>(dlsym(lib, name));
  return out != nullptr;
}

void load_once() noexcept {
  void* lib = dlopen("libasound.so.5", RTLD_NOW | RTLD_LOCAL);
  if (!lib) {
    g_load = ENOENT;
    return;
  }
  const bool ok = find(lib, "snd_pcm_open", g_api.open) && find(lib, "snd_pcm_set_params", g_api.set_params) &&
                  find(lib, "snd_pcm_readi", g_api.readi) && find(lib, "snd_pcm_writei", g_api.writei) &&
                  find(lib, "snd_pcm_wait", g_api.wait) && find(lib, "snd_pcm_recover", g_api.recover) &&
                  find(lib, "snd_pcm_close", g_api.close) && find(lib, "snd_strerror", g_api.strerror);
  g_load = ok ? 0 : ENOSYS;
}

int load() noexcept {
  std::call_once(g_once, load_once);
  return g_load;
}

// libasound returns negative errno values; ours are positive.
int err_of(long r) noexcept { return r < 0 ? static_cast<int>(-r) : EIO; }

// An overrun or underrun (EPIPE) or a suspended stream (ESTRPIPE): snd_pcm_recover restarts
// the stream. Only these are counted as overruns; any other error is returned as it is.
bool is_xrun(long r) noexcept { return r == -EPIPE || r == -ESTRPIPE; }

} // namespace

int SndPcm::open(const char* device, bool capture, unsigned channels, unsigned rate, unsigned latency_us) noexcept {
  close();
  if (const int e = load()) return e;
  snd_pcm_t* pcm = nullptr;
  // Capture opens non-blocking: read() waits only in snd_pcm_wait (bounded by its wait_ms),
  // never inside snd_pcm_readi, so a stalled device cannot hold mic's network thread.
  int r = g_api.open(&pcm, device, capture ? SND_PCM_STREAM_CAPTURE : SND_PCM_STREAM_PLAYBACK,
                     capture ? SND_PCM_NONBLOCK : 0);
  if (r < 0) return err_of(r);
  r = g_api.set_params(pcm, SND_PCM_FORMAT_S16_LE, SND_PCM_ACCESS_RW_INTERLEAVED, channels, rate, 1, latency_us);
  if (r < 0) {
    g_api.close(pcm);
    return err_of(r);
  }
  pcm_ = pcm;
  capture_ = capture;
  channels_ = channels;
  xruns_ = 0;
  return 0;
}

long SndPcm::read(std::int16_t* buf, std::size_t frames, int wait_ms) noexcept {
  if (!pcm_ || !capture_) return -EBADF;
  auto* pcm = static_cast<snd_pcm_t*>(pcm_);
  const int w = g_api.wait(pcm, wait_ms);
  if (w == 0) return 0;  // nothing came in time
  const snd_pcm_sframes_t n = w < 0 ? w : g_api.readi(pcm, buf, frames);
  if (n == -EAGAIN) return 0;
  if (n < 0) {
    if (!is_xrun(n)) return -err_of(n);
    const int r = g_api.recover(pcm, static_cast<int>(n), 1);
    if (r < 0) return -err_of(r);
    ++xruns_;  // counted only once the stream runs again
    return 0;
  }
  return static_cast<long>(n);
}

long SndPcm::write(const std::int16_t* buf, std::size_t frames) noexcept {
  if (!pcm_ || capture_) return -EBADF;
  auto* pcm = static_cast<snd_pcm_t*>(pcm_);
  // A positive short write leaves the rest of the block: write it too, so no samples are lost
  // while the reference ring holds the whole block. At most 3 recoveries per call.
  std::size_t done = 0;
  int recoveries = 0, idle = 0;
  while (done < frames) {
    const snd_pcm_sframes_t n = g_api.writei(pcm, buf + done * channels_, frames - done);
    if (n > 0) {
      done += static_cast<std::size_t>(n);
      idle = 0;
      continue;
    }
    if (n == 0 || n == -EAGAIN || n == -EINTR) {
      if (++idle > 3) return -EIO;  // a blocking stream that takes nothing: give up, do not spin
      continue;
    }
    if (!is_xrun(n) || ++recoveries > 3) return -err_of(n);
    const int r = g_api.recover(pcm, static_cast<int>(n), 1);
    if (r < 0) return -err_of(r);
    ++xruns_;  // counted only once the stream runs again
  }
  return static_cast<long>(done);
}

void SndPcm::close() noexcept {
  if (pcm_) g_api.close(static_cast<snd_pcm_t*>(pcm_));
  pcm_ = nullptr;
}

const char* SndPcm::error_text(int err) noexcept {
  if (err == ENOENT && g_load == ENOENT) return "libasound is not in this image (no sound stack)";
  if (g_load == 0 && g_api.strerror) return g_api.strerror(-err);
  return std::strerror(err);
}

#else  // no ALSA header at build time

int SndPcm::open(const char*, bool, unsigned, unsigned, unsigned) noexcept { return ENOENT; }
long SndPcm::read(std::int16_t*, std::size_t, int) noexcept { return -EBADF; }
long SndPcm::write(const std::int16_t*, std::size_t) noexcept { return -EBADF; }
void SndPcm::close() noexcept { pcm_ = nullptr; }
const char* SndPcm::error_text(int err) noexcept {
  return err == ENOENT ? "built without the sound headers (no sound stack)" : std::strerror(err);
}

#endif

} // namespace po::qnx

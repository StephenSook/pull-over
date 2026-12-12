#include "qnx/snd.hpp"

#include <alsa/asoundlib.h>

#include <cerrno>
#include <cstring>
#include <dlfcn.h>
#include <mutex>

namespace po::qnx {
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

} // namespace

int SndPcm::open(const char* device, bool capture, unsigned channels, unsigned rate, unsigned latency_us) noexcept {
  close();
  if (const int e = load()) return e;
  snd_pcm_t* pcm = nullptr;
  int r = g_api.open(&pcm, device, capture ? SND_PCM_STREAM_CAPTURE : SND_PCM_STREAM_PLAYBACK, 0);
  if (r < 0) return err_of(r);
  r = g_api.set_params(pcm, SND_PCM_FORMAT_S16_LE, SND_PCM_ACCESS_RW_INTERLEAVED, channels, rate, 1, latency_us);
  if (r < 0) {
    g_api.close(pcm);
    return err_of(r);
  }
  pcm_ = pcm;
  capture_ = capture;
  xruns_ = 0;
  return 0;
}

long SndPcm::read(std::int16_t* buf, std::size_t frames, int wait_ms) noexcept {
  if (!pcm_ || !capture_) return -EBADF;
  auto* pcm = static_cast<snd_pcm_t*>(pcm_);
  const int w = g_api.wait(pcm, wait_ms);
  if (w == 0) return 0;  // nothing came in time
  snd_pcm_sframes_t n = w < 0 ? w : g_api.readi(pcm, buf, frames);
  if (n == -EAGAIN) return 0;
  if (n < 0) {
    ++xruns_;
    const int r = g_api.recover(pcm, static_cast<int>(n), 1);
    return r < 0 ? -err_of(r) : 0;
  }
  return static_cast<long>(n);
}

long SndPcm::write(const std::int16_t* buf, std::size_t frames) noexcept {
  if (!pcm_ || capture_) return -EBADF;
  auto* pcm = static_cast<snd_pcm_t*>(pcm_);
  snd_pcm_sframes_t n = g_api.writei(pcm, buf, frames);
  if (n < 0) {
    ++xruns_;
    const int r = g_api.recover(pcm, static_cast<int>(n), 1);
    if (r < 0) return -err_of(r);
    n = g_api.writei(pcm, buf, frames);
    if (n < 0) return -err_of(n);
  }
  return static_cast<long>(n);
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

} // namespace po::qnx

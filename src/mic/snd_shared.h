// mic's sound source, as its two threads share it (src/mic/main.cpp g_net, always under
// g_net.mu): whether the network thread has the device open, and the label its blocks carry.
// Kept apart from QNX so a host test can run the orders the two threads can take
// (tests/host/test_snd_shared.cpp). `Net` is any type with the fields used here.
//
// The rule: the open state and the label are written together, under the lock, and only for the
// newest source request (gen). A thread never writes a label it read before it took the lock.
// Lane PO-SND, docs/lanes/po-snd.md.
#pragma once

#include <cstddef>
#include <cstdint>
#include <cstring>

namespace po::mic {

// Network thread: the device for request `gen` is open and capturing. Publishes that with the
// newest label (raw_src, which a same-device reselect changes in place) and empties the queue
// (a new stream). False, and nothing changed, when a newer request replaced `gen`.
template <class Net>
bool snd_publish_open(Net& n, std::uint32_t gen) noexcept {
  if (n.gen != gen) return false;
  n.snd_open = true;
  n.src = n.raw_src;
  n.head = n.size = 0;
  n.primed = false;
  return true;
}

// Network thread: the device is about to be closed.
template <class Net>
void snd_publish_closed(Net& n) noexcept {
  n.snd_open = false;
}

// Dispatch thread: may a sound request for `path` keep the device that is open? Only when it is
// open (published) and is that device.
template <class Net>
bool snd_same_open(const Net& n, const char* path) noexcept {
  return n.snd_open && n.snd && std::strcmp(n.want, path) == 0;
}

// Dispatch thread: the same device chosen again with `label`. The label changes in place; what
// was queued under the old label is dropped, and label_gen tells the network thread to drop
// what its repeat check still holds.
template <class Net>
void snd_publish_label(Net& n, std::uint32_t label) noexcept {
  n.raw_src = label;
  n.src = label;
  n.head = n.size = 0;
  n.primed = false;
  ++n.label_gen;
}

} // namespace po::mic

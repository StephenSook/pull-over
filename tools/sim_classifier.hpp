// The classifier process modelled on the host, block by block (src/classifier/main.cpp
// on_block() and judge()), for tools/po_sim.cpp and tools/po_tapsim.cpp.
#pragma once

#include "classifier/sirennet.hpp"
#include "core/audio.hpp"

#include <array>
#include <cstring>

namespace po::sim {

namespace pc = po::classifier;
namespace nm = pullover::model;

inline constexpr std::size_t kFrames = static_cast<std::size_t>(nm::kFrames);
inline constexpr std::size_t kHalf = po::core::kBlockSamples / 2;

class Classifier {
 public:
  explicit Classifier(std::size_t hop) : hop_(hop) {}

  // Returns true when this block completed a window the network calls siren.
  bool on_block(const std::int16_t* samples) {
    bool siren = false;
    if (have_tail_) {
      std::memcpy(joined_, tail_, sizeof tail_);
      std::memcpy(joined_ + kHalf, samples, kHalf * sizeof(std::int16_t));
      push(joined_);
    }
    push(samples);
    std::memcpy(tail_, samples + kHalf, sizeof tail_);
    have_tail_ = true;
    if (seen_ >= kFrames && since_ >= hop_) {
      since_ = 0;
      for (std::size_t k = 0; k < kFrames; ++k) order_[k] = &frames_[(seen_ - kFrames + k) % kFrames];
      pc::quantize(order_, input_);
      net_.forward(input_, logits_);
      siren = pc::Net::siren(logits_);
      ++windows_;
    }
    return siren;
  }
  std::size_t windows() const { return windows_; }
  // The classifier's reset_frontend(): after a missed block the next window starts afresh.
  void reset() {
    have_tail_ = false;
    seen_ = 0;
    since_ = 0;
  }

 private:
  void push(const std::int16_t* pcm) {
    fe_.frame(pcm, frames_[seen_ % kFrames]);
    ++seen_;
    ++since_;
  }
  std::size_t hop_;
  pc::FrontEnd fe_;
  pc::Net net_;
  std::array<pc::LogMelFrame, kFrames> frames_{};
  const pc::LogMelFrame* order_[kFrames]{};
  pc::Input input_{};
  pc::Logits logits_{};
  std::int16_t tail_[kHalf]{};
  std::int16_t joined_[po::core::kBlockSamples]{};
  bool have_tail_ = false;
  std::size_t seen_ = 0;
  std::size_t since_ = 0;
  std::size_t windows_ = 0;
};

} // namespace po::sim

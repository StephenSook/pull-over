cmake_minimum_required(VERSION 3.22)
project(PullOverHost LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

option(PO_SANITIZERS "Enable AddressSanitizer and UndefinedBehaviorSanitizer" OFF)
add_compile_options(-Wall -Wextra -Wpedantic -Werror)
if(PO_SANITIZERS)
  add_compile_options(-fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer)
  add_link_options(-fsanitize=address,undefined)
endif()

add_library(po_core STATIC
  src/core/fft.cpp
  src/core/nlms.cpp
  src/core/replay.cpp
  src/core/siren.cpp
  src/core/state.cpp
  src/core/trend.cpp
)
target_include_directories(po_core PUBLIC src)
target_compile_options(po_core PRIVATE -fno-exceptions -fno-rtti)

add_executable(po_replay tools/po_replay.cpp)
target_link_libraries(po_replay PRIVATE po_core)

# The trend's host evaluation: one line per block with the trend (ml/trend/host_eval.py).
add_executable(po_trend tools/po_trend.cpp)
target_link_libraries(po_trend PRIVATE po_core)

# Host model of the listener and the classifier, for offline evaluation (ml/sim_eval.py).
add_executable(po_sim tools/po_sim.cpp)
target_include_directories(po_sim PRIVATE ml/export)
target_link_libraries(po_sim PRIVATE po_core)

# Replays a guest recording made by tests/target/po_tap.cpp through the same decision path.
add_executable(po_tapsim tools/po_tapsim.cpp)
target_include_directories(po_tapsim PRIVATE ml/export)
target_link_libraries(po_tapsim PRIVATE po_core)

# The int8 known-answer test on the host (the same source runs in the guest).
add_executable(po_kat_host tests/target/po_kat.cpp)
target_include_directories(po_kat_host PRIVATE ml/export)
target_link_libraries(po_kat_host PRIVATE po_core)

include(CTest)
if(BUILD_TESTING)
  function(po_test name)
    add_executable(test_${name} tests/host/test_${name}.cpp)
    target_link_libraries(test_${name} PRIVATE po_core)
    add_test(NAME ${name} COMMAND test_${name})
  endfunction()
  po_test(fft)
  po_test(siren)
  po_test(gate)
  po_test(state)
  po_test(state_flicker)
  po_test(fusion)
  po_test(allocations)
  po_test(replay)
  po_test(lease)
  po_test(wav_stream)
  po_test(delay)
  po_test(double_talk)
  po_test(repeat)
  po_test(snd_shared)
  po_test(trend)
  # Every logit of the int8 known-answer test (ml/export/KAT.md), exactly, on the host.
  add_test(NAME kat_host COMMAND po_kat_host ${CMAKE_SOURCE_DIR}/ml/export/kat.bin)
endif()

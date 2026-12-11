# S0 QNX API probes. Build inside the QNX SDP environment:
#   source ~/qnx800/qnxsdp-env.sh && make -C probes/s0
# Binaries go to build-qnx/s0/ (gitignored); they are never committed.

QCXX     ?= q++
CXXFLAGS ?= -Vgcc_ntox86_64_cxx -std=c++20 -D_QNX_SOURCE -O2 -Wall -Wextra -Werror
OUT      ?= ../../build-qnx/s0

PROBES := p1_channel p2_timer p3_resmgr p4_prio p5_ability p6_death p7_shm p8_dummy p9_toolchain
BINS   := $(addprefix $(OUT)/,$(PROBES))

LDLIBS_p5_ability := -lslog2

.PHONY: all clean
all: $(BINS)

$(OUT):
	mkdir -p $@

$(OUT)/%: %.cpp s0.h | $(OUT)
	$(QCXX) $(CXXFLAGS) -o $@ $< $(LDLIBS_$*)

clean:
	$(RM) $(BINS)

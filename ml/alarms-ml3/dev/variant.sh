#!/bin/bash
# Lane PO-ML3 development only (seen data): one constant variant, scored against build 3.
# variant.sh <label> <tolHz> <runBlocks> <bf> <ptb> <bins>  : build a scratch copy with these constants, score it
set -e
S=${ML3_DEV:?set ML3_DEV to the work folder}; W=$(cd "$(dirname "$0")/../../.." && pwd); L=$1
D=$S/var/$L; mkdir -p $D; cp -R $W/src $W/tools $D/
sed -i '' -e "s/kPlainToleranceHz = [0-9.]*;/kPlainToleranceHz = $2;/" -e "s/kPlainRunBlocks = [0-9]*;/kPlainRunBlocks = $3;/" \
  -e "s/kPlainBandFraction = [0-9.]*;/kPlainBandFraction = $4;/" -e "s/kPlainPeakFraction = [0-9.]*;/kPlainPeakFraction = $5;/" \
  -e "s/kPlainMaxBins = [0-9.]*;/kPlainMaxBins = $6;/" -e "s/kPlainEdgeHz = [0-9.]*;/kPlainEdgeHz = ${7:-31.25};/" $D/src/core/tuning.hpp
grep -n "kPlain" $D/src/core/tuning.hpp | cut -c1-90 > $D/consts.txt
c++ -std=c++20 -O2 -DNDEBUG -Wall -Wextra -Werror -I$D/src -I$W/ml/export $D/tools/po_sim.cpp $D/src/core/*.cpp -o $D/po_sim
cd $S && python3 -I "$W/ml/alarms-ml3/dev/ev.py" $D/po_sim $L > $D/ev.log
python3 -I "$W/ml/alarms-ml3/dev/cmp.py" b3 $L > $D/cmp.txt
grep -E 'TOTAL|lost' $D/cmp.txt

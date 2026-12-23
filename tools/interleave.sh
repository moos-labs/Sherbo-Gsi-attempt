#!/usr/bin/env bash
# Measure interleaving per step, from the lines' own fields.
#
# This lives in its own file so it can be tested without Loki and without a run: the gate is a
# property of two lists of lines, and a gate that can only be exercised by a 30-second control
# is a gate that gets rewritten without evidence. tools/test-interleave.sh drives it with
# synthetic streams, including the two-burst case that a single burst test would pass.
#
# Inputs are the two field files tools/log-proof.sh builds:
#   log fields: run SEP step SEP LOG SEP seq SEP mono SEP text
#   hb fields : run SEP seq SEP HB SEP mono
#
# For every step with enough lines to judge:
#   hb_between     heartbeats whose seq falls between two adjacent LOG seqs of that step
#   expected_hb    what hb_between should be if the lines were claimed as they were printed:
#                  the step's own mono span divided by the heartbeat cadence
#   tail_after_hb  lines of that step claimed after the run's last heartbeat. A tee that holds
#                  its lines and writes them at the end lands its whole burst there; a
#                  two-burst tee lands its second half there. Both are caught by this, and by
#                  nothing else when the first half is live.
# A step is interleaved only when hb_between >= expected_hb - 1 (one heartbeat of slack) and
# tail_after_hb == 0. Fewer than three lines, or fewer than two heartbeats, is undecidable -
# never a pass.

interleave_measure() { # log-fields hb-fields run-id cadence-ms
  local lf="$1" hf="$2" run="$3" cadence="$4"
  awk -F"$(printf '\x01')" -v run="$run" -v cadence="$cadence" '
    FNR==1 { f++ }
    f==1 {
      if ($1==run && $3=="LOG") { n++; nlines++; st=$2; cnt[st]++; k=st SUBSEP cnt[st]; lseq[k]=$4+0; lmono[k]=$5+0; steps[st]=1 }
      next
    }
    f==2 {
      if ($1==run && $3=="HB") { nh++; hs[nh]=$2+0; hm[nh]=$4+0; if (hmax==0 || $4+0>hmax) hmax=$4+0 }
      next
    }
    END {
      if (nh < 2) { printf "VERDICT undecidable reason=too-few-heartbeats need_hb=2 have_hb=%d need_lines=3\n", nh; exit }
      verdict="true"
      for (st in steps) {
        n=0
        for (i=1;i<=cnt[st];i++) { k=st SUBSEP i; n++; sq[n]=lseq[k]; mo[n]=lmono[k] }
        for (i=1;i<=n;i++) for (j=i+1;j<=n;j++) if (sq[j]<sq[i]) { t=sq[i];sq[i]=sq[j];sq[j]=t; t=mo[i];mo[i]=mo[j];mo[j]=t }
        if (n < 3) { printf "STEP %s undecidable 0 0 0 %d gap_max_ms=0 reason=too-few-lines need_lines=3 have_lines=%d\n", st, n, n; if (verdict=="true") verdict="undecidable"; continue }
        hb=0
        for (h=1;h<=nh;h++) for (i=1;i<n;i++) if (hs[h] > sq[i] && hs[h] < sq[i+1]) { hb++; break }
        span=(mo[n]-mo[1])/1000
        expected=int(span/cadence); if (expected < 1) expected=1
        need=expected; if (need < 1) need=1
        tail=0
        for (i=1;i<=n;i++) if (mo[i] > hmax) tail++
        ok="false"
        if (hb >= need && tail == 0) ok="true"
        # the largest gap between adjacent lines of the step, on the mono= the chain itself
        # carries: reported
        # so a reader can see how much room the live tee had between flushes, not gated on, because
        # a quiet step legitimately has long gaps and gating on them would false-red a correct run
        gapmax=0
        for (i=1;i<n;i++) { d=(mo[i+1]-mo[i])/1000; if (d>gapmax) gapmax=d }
        printf "STEP %s %s %d %d %d %d gap_max_ms=%d max_mono=%d\n", st, ok, hb, expected, tail, n, gapmax, mo[n]
        if (ok=="false") verdict="false"
      }
      # the criterion, on the line, with its numbers: at least 3 lines in the step, at least 2
      # heartbeats in the run, and at least as many heartbeats landing between adjacent lines of the
      # step as the mono span of that step allows. Undecidable is computed from those numbers,
      # a feeling about the run.
      printf "VERDICT %s criterion=lines>=3_and_heartbeats>=2_and_hb_between>=expected need_lines=3 need_hb=2 have_lines=%d have_hb=%d hmax=%d\n", verdict, nlines, nh, hmax+0
    }
  ' "$lf" "$hf"
}

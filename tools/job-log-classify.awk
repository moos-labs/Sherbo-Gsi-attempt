# Classify every line of a job log into exactly one class, so nothing is dropped without
# being counted. Extracted from tools/log-proof.sh so it can be driven by a test: the
# classification is what decides which step a line belongs to and whether the stream lost it,
# so it is the part that must not be trusted on its name.
#
# usage: awk -v SEP="$(printf '\x01')" -v SF=<stream-lines> -f tools/job-log-classify.awk <stream-lines> <job-log>
#   writes /tmp/proof-local-from-joblog.txt, /tmp/proof-excepted.count, /tmp/proof-steps.txt
    BEGIN { printf "" > "/tmp/proof-annot-per-step.txt"; printf "" > "/tmp/proof-actions.txt" }
    # the stream file is identified by NAME, not by an FNR counter: an empty stream file never
    # advances the counter, and then the whole job log is read as if it were the stream. That
    # made every action step read no-output in a fixture with an empty stream.
    FILENAME==SF { S[$0]++; next }
    {
      if (substr($0,1,13)=="##[group]Run ") {
        ns++; nm[ns]=substr($0,14); cur=ns; inrun=1; depth=1
        # an action step's output is in the job log like any other line: it was unattributed,
        # not unavailable, so it is compared like any other step. Only the measurement step is
        # excepted, because its own output quotes the lines it measured.
        excl[cur] = (nm[ns] ~ /prove-stream-carries-job-log/)
        hdr++; next
      }
      # A group the step or the action printed itself. It is NOT the runner echoing a script:
      # the runner's echo is the Run group's own header block, which ends at that group's
      # endgroup. Treating every in-group line as echo silently dropped an action's output,
      # which is where most of an action's lines live - checkout prints nested groups.
      # NOTE the length: "##[group]" is nine characters, and this branch compared thirteen, so
      # it never matched and every group header a step or an action printed was counted as a line
      # of output. Measured on job 158198898818's shape.
      if (substr($0,1,9)=="##[group]") {
        if (inrun) { depth++ } else { depth=1 }
        hdr++; next
      }
      if (substr($0,1,12)=="##[endgroup]") {
        if (inrun && depth<=1) { inrun=0; depth=0 }
        else if (depth>0) { depth-- }
        hdr++; next
      }
      # the echo block: the Run group's own header, and nothing else
      if (inrun) { echoed++; next }
      if (cur>0 && !excl[cur]) {
        # the tee own event lines are printed to stdout and deliberately not streamed: they
        # are the tee talking about itself, not log content. Counted as their own class rather
        # than compared, so they cannot read as lines the stream lost.
        if (substr($0,1,8)=="LOG TEE ") { tee_events++; next }
        # the runner writes its own annotation into a step group when the step fails
        # (##[error]Process completed with exit code 1. and siblings). It is the runner
        # talking, not the step: no tee of the step stdout can ever carry it, so counting it
        # as a line the stream lost is a false finding of exactly the kind this proof exists
        # to stop. Counted as its own class, named on the line, and bounded by the number of
        # shell steps - one annotation per step is the most the runner writes.
        # ONLY the annotation form evidenced in a real job log is excepted, and only when the
        # stream does not carry the line: ##[error]Process completed with exit code N., seen in
        # run 51218657922. A line that starts with ##[ and is in the stream is a streamed line
        # like any other, so it is compared and counted as streamed - the class must never
        # swallow a line the stream really carries. Anything else that starts with ##[ and is
        # not in the stream stays compared, and reads as uncovered. New forms are added here by
        # name with the run they were observed in, never because they look like the runner.
        if (!($0 in S) && $0 ~ /^##\[error\]Process completed with exit code [0-9]+\.$/) { annot++; annotp[cur]++; next }
        # the step names itself with a streamed banner, so the name comes from a line the
        # stream carries rather than from the runner echo of the script first line - the
        # banner used to be printed before the tee was attached, which is why three steps
        # read as lines the stream had lost.
        if (!(cur in sname) && substr($0,1,5)=="STEP ") { sname[cur]=substr($0,6) }
        cnt[cur]++
        if ($0 in S) hit[cur]++
        print $0 > "/tmp/proof-local-from-joblog.txt"
        next
      }
      excepted++
      next
    }
    END {
      printf "%d %d %d %d %d\n", excepted, echoed, hdr, tee_events, annot+0 > "/tmp/proof-excepted.count"
      # per step, because the bound on this class is per step: a bound aggregated over the job
      # lets every annotation sit in one step and still pass
      for (i=1;i<=ns;i++) {
        h=nm[i]
        if (i in sname) { name=sname[i] }
        else {
          name=h
          if (substr(h,1,11)=="echo \"STEP ") { name=substr(h,12); if (substr(name,length(name),1)=="\"") name=substr(name,1,length(name)-1) }
          else if (substr(h,1,4)=="Run ") { name=substr(h,5) }
        }
        nmn[i]=name
        printf "%s|%d\n", nmn[i], annotp[i]+0 >> "/tmp/proof-annot-per-step.txt"
        st = (cnt[i]==0) ? "no-output" : (hit[i]==0 ? "UNCOVERED" : (hit[i]<cnt[i] ? "PARTIAL" : "streamed"))
        # action steps keep their own file so the proof can say how many there are and how many
        # of them the stream actually carries. They are judged by the same rule as any step.
        if (h ~ /^actions\//) {
          printf "%s|%d|%d|%s\n", name, cnt[i]+0, hit[i]+0, st >> "/tmp/proof-actions.txt"
          printf "%s|%d|%d|%s\n", name, cnt[i]+0, hit[i]+0, st
          continue
        }
        if (excl[i]) { printf "%s|%d|%d|excepted\n", name, cnt[i]+0, hit[i]+0; continue }
        printf "%s|%d|%d|%s\n", name, cnt[i]+0, hit[i]+0, st
      }
    }

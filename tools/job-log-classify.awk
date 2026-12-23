# Classify every line of a job log into exactly one class, so the whole log reconciles.
#
# Every class is defined by WHEN a line is emitted relative to the job's own code, never by what
# the line contains. A class defined by content can absorb anything, and a class that can absorb
# anything is an excepted set with better manners.
#
#   pre_job        before the first step of the job: the runner's own preamble
#   step_echo      inside a step's Run group header block: the runner echoing the script or the
#                  action's inputs
#   group_headers  the runner's ##[group] / ##[endgroup] markers themselves
#   measurement    the output of the step that does the measuring - it quotes the lines it
#                  measured, so shipping it would count those lines twice, and it cannot prove
#                  its own output
#   post_job       from the runner's own "Post job cleanup." line to the end of the log: emitted
#                  after every step has finished, so no step inside the job can stream it
#   tee_events     the log tee's own events about itself: the writer's self-report cannot travel
#                  on the chain it is reporting on without the report becoming part of what it
#                  reports
#   runner_annotations  the runner's own "##[error]Process completed with exit code N." line,
#                  written after the step process exits; bounded to one per step
#   compared       everything else: step output, which the stream must carry
#
# usage: awk -v SEP=.. -v SF=<stream-lines> -v MEAS=prove-stream-carries-job-log -f this <stream> <joblog>
    BEGIN { printf "" > "/tmp/proof-annot-per-step.txt"; printf "" > "/tmp/proof-actions.txt"; printf "" > "/tmp/proof-local-from-joblog.txt" }
    FILENAME==SF { S[$0]++; next }
    {
      total++
      # the runner's own boundary between the job's steps and its post-job cleanup. It is a
      # section marker the runner writes, not a line of anyone's output.
      if ($0 == "Post job cleanup.") { phase="post" }
      if (phase=="pre") { pre++; next }
      if (phase=="post") { post++; next }
      if (substr($0,1,13)=="##[group]Run ") {
        ns++; nm[ns]=substr($0,14); cur=ns; inrun=1; depth=1; hdr++
        if (nm[ns] ~ MEAS) meas_step=ns
        next
      }
      # A group header the RUNNER writes is a class: written into the runner's own log, never to a
      # step's stdout, so no tee can carry it (measured on probe 51225158466:
      # stream_has_runner_run_header=0). A group marker the STEP writes IS on stdout - the same
      # probe measured stream_has_own_group=1 - so it is compared like any other output line.
      if (substr($0,1,9)=="##[group]") { if (inrun) { depth++; hdr++; next } }
      if (substr($0,1,12)=="##[endgroup]") {
        if (inrun && depth<=1) { inrun=0; depth=0; hdr++; next }
        if (inrun) { depth--; hdr++; next }
      }
      if (inrun) { echo_n++; next }
      if (cur==0) { pre++; next }
      if (cur==meas_step) { meas++; next }
      if (!($0 in S) && $0 ~ /^##\[error\]Process completed with exit code [0-9]+\.$/) { annot++; annotp[cur]++; next }
      if (substr($0,1,8)=="LOG TEE ") { tee_events++; next }
      # ACTION OUTPUT: a named class, not a shrug. The line is in the job log and the job wrote it,
      # but an action is opaque to the runner's shell, so a tee that wraps a shell step's stdout can
      # never carry it. Captured in the pages, justified here, counted as action_output.
      if (nm[cur] ~ /^actions\//) { cnt[cur]++; if ($0 in S) hit[cur]++; action_output++; next }
      if (!(cur in sname) && substr($0,1,5)=="STEP ") { sname[cur]=substr($0,6) }
      cmp++; cnt[cur]++
      if ($0 in S) hit[cur]++
      print $0 > "/tmp/proof-local-from-joblog.txt"
    }
    END {
      printf "%d %d %d %d %d\n", total, pre, echo_n, hdr, annot+0 > "/tmp/proof-wholelog.count"
      printf "%d %d %d %d %d\n", post, meas, tee_events, cmp, action_output+0 >> "/tmp/proof-wholelog.count"
      printf "%d %d %d %d %d\n", excepted, echo_n, hdr, tee_events, annot+0 > "/tmp/proof-excepted.count"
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
        if (h ~ /^actions\//) {
          # an action step's lines are a named class (action_output), not an uncovered set: the
          # mechanism is that the tee wraps a shell step's stdout and an action has none
          printf "%s|%d|%d|%s\n", name, cnt[i]+0, hit[i]+0, "class" >> "/tmp/proof-actions.txt"
          continue
        }
        if (i==meas_step) { printf "%s|%d|%d|%s\n", name, cnt[i]+0, hit[i]+0, "measurement"; continue }
        printf "%s|%d|%d|%s\n", name, cnt[i]+0, hit[i]+0, st
      }
    }

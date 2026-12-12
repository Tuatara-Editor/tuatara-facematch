;;;; test/bench.lisp --- The facematch package's speed benchmarks, run by Tuatara's speed harness.
;;;; Copyright (C) 2026 Michael A Jones.  GPL-3.0-or-later; see LICENSE.
;;;;
;;;; Run with the package loaded and Tuatara's test system, by the speed
;;;; harness (speed-env.sh TREE REPOSITORY), which gives the SPEED-...
;;;; functions used here. The engine is never run, nor are the photos copied
;;;; or the sandbox started: a made-up engine takes the place of
;;;; RUN-ON-COPIES-FOR-REPORT and answers, after a pause, a report of one
;;;; result for each candidate. What is measured is the package's own work
;;;; on the editor's side, on a directory of invented, empty photos made in
;;;; the harness' work directory. Measured: the package loaded from source and
;;;; from its compiled files; the arguments and the ranking made for 1,000 to
;;;; 100,000 photos; in a rimu list of 10,000 photos, the marks, a comparison
;;;; started, keys typed while the engine runs, the ranking taken in and the
;;;; frame after, keys and frames in the ranked list, the ranking shown
;;;; beside the names of the list itself and hidden again; the processor at
;;;; rest. Each figure is a SPEED line beside its budget, with OVER past it.

(in-package #:tuatara.tests)

(defparameter *facematch-bench-root*
  (merge-pathnames "../" (make-pathname :name nil :type nil :defaults *load-truename*))
  "The directory of the facematch package.")

(defparameter *facematch-bench-photos* 10000
  "How many invented photos the rimu list holds.")

(defparameter *facematch-bench-directory*
  (format nil "~a/facematch-bench/photos/" (uiop:getenv "TUATARA_SPEED_WORK"))
  "The directory of invented, empty photos the benchmarks list.")

(defparameter *facematch-bench-engine-seconds* 4
  "How long the made-up engine takes, while the keys typed meanwhile are timed.")

(defvar *facematch-bench-engine-running* nil
  "True while the made-up engine is making its pause.")

(defvar *facematch-bench-parts* '()
  "How long each function named in FACEMATCH-BENCH-NOTED took when it was called, as (NAME . MS),
newest first.")

(defvar *facematch-bench-take-in* '()
  "The milliseconds each taking in of a comparison's job lasted, newest first.")

(defun facematch-bench-make-photos ()
  "Make the directory of invented photos when it is not there with the number asked."
  (let ((directory (uiop:ensure-directory-pathname *facematch-bench-directory*)))
    (when (/= *facematch-bench-photos* (length (uiop:directory-files directory)))
      (ensure-directories-exist directory)
      (dotimes (k *facematch-bench-photos*)
        (with-open-file (out (format nil "~aphoto-~5,'0d.jpg" *facematch-bench-directory* k)
                             :direction :output :if-exists :supersede)
          (write-string "not really a picture" out))))))

(defun facematch-bench-report-text (masters candidates)
  "The text of the report a made-up engine prints for MASTERS and CANDIDATES, lists of copies' names: each
candidate with a probability by its place."
  (with-output-to-string (out)
    (format out "{\"masters\":[~{\"~a\"~^,~}],\"model\":\"AuraFace-v1\",\"detector\":\"YuNet 2023mar\",~
                 \"calibration\":\"LFW, 6000 labelled pairs at even odds\",\"results\":["
            masters)
    (loop for candidate in candidates
          for k from 0
          do (format out "~:[,~;~]{\"photo\":\"~a\",\"faces\":~d,\"similarity\":~,4f,\"probability\":~,1f,~
                          \"label\":\"Likely\"}"
                     (zerop k) candidate (1+ (mod k 3)) (/ (mod (* k 7919) 1000) 1000.0)
                     (/ (mod (* k 7919) 1000) 10.0)))
    (format out "],\"errors\":[]}")))

(defun facematch-bench-engine (program groups arguments &rest keys)
  "A made-up engine, in place of RUN-ON-COPIES-FOR-REPORT: its report read, the copies' names with the photos' own
paths, after *FACEMATCH-BENCH-ENGINE-SECONDS*."
  (declare (ignore program arguments keys))
  (let* ((names (make-hash-table :test 'equal))
         (masters (loop for path in (cdr (assoc "master" groups :test #'string=))
                        for k from 1
                        for copy = (format nil "/tmp/files/master-~d.jpg" k)
                        do (setf (gethash copy names) path)
                        collect copy))
         (candidates (loop for path in (cdr (assoc "candidate" groups :test #'string=))
                           for k from 1
                           for copy = (format nil "/tmp/files/candidate-~d.jpg" k)
                           do (setf (gethash copy names) path)
                           collect copy))
         (report (tuatara.text:json-read (facematch-bench-report-text masters candidates))))
    (setf *facematch-bench-engine-running* t)
    (sleep *facematch-bench-engine-seconds*)
    (setf *facematch-bench-engine-running* nil)
    (values report names nil)))

(defparameter *facematch-bench-noted*
  '(tuatara:rimu-show-paths facematch::facematch-show-ranking-in)
  "The functions the milliseconds of which are noted when they are called.")

(defun facematch-bench-note-parts (on)
  "Have each of *FACEMATCH-BENCH-NOTED* note its milliseconds in *FACEMATCH-BENCH-PARTS* when ON, else stop."
  (dolist (name *facematch-bench-noted*)
    (if on
        (let ((name name))
          (sb-int:encapsulate name 'bench
                              (lambda (function &rest arguments)
                                (let ((t0 (tuatara.bench::monotonic-seconds)))
                                  (multiple-value-prog1 (apply function arguments)
                                    (push (cons name (speed-ms t0)) *facematch-bench-parts*))))))
        (sb-int:unencapsulate name 'bench))))

(defun facematch-bench-verdict (figure budget)
  "OVER when FIGURE is past BUDGET, else empty."
  (if (> figure budget) "  OVER" ""))

(defun facematch-bench-keys (label box ms-budget &key (p95-budget ms-budget) (kib-budget 64))
  "Print the keys timed in BOX under LABEL: the slowest in MS-BUDGET, the 95th percentile in P95-BUDGET, KiB a key
in KIB-BUDGET, no wait on the editor's thread."
  (destructuring-bind (&key count p95 max kib waits &allow-other-keys) (speed-summary (car box))
    (speed-report (format nil "facematch ~a" label) (car box))
    (format t "~&SPEED   budget: max ~d ms~a, p95 ~d ms~a, ~d KiB~a, no wait~a~@[ (only ~d keys)~]~%" ms-budget
            (facematch-bench-verdict max ms-budget) p95-budget (facematch-bench-verdict p95 p95-budget) kib-budget
            (facematch-bench-verdict kib kib-budget) (if waits "  OVER" "") (and (< count 3) count))))

(defun facematch-bench-timed (function)
  "The milliseconds and KiB FUNCTION, a function of none, takes, with the collector run first, as two values."
  (sb-ext:gc :full t)
  (let ((t0 (tuatara.bench::monotonic-seconds)) (b0 (tuatara.bench::bytes-consed)))
    (funcall function)
    (values (speed-ms t0) (round (- (tuatara.bench::bytes-consed) b0) 1024))))

(defun facematch-bench-functions ()
  "Print, for 1,000, 10,000 and 100,000 photos, what the package makes of them off the keys: the engine's
arguments, the ranking of a report, and the words over the list."
  (dolist (count '(1000 10000 100000))
    (let* ((masters (list "/tmp/files/master-1.jpg"))
           (candidates (loop for k below count collect (format nil "/tmp/files/candidate-~d.jpg" k)))
           (names (make-hash-table :test 'equal))
           (report (tuatara.text:json-read (facematch-bench-report-text masters candidates))))
      (loop for c in (cons (first masters) candidates) do (setf (gethash c names) (format nil "/case/~a" c)))
      (flet ((line (what function budget)
               (multiple-value-bind (ms kib) (facematch-bench-timed function)
                 (format t "~&SPEED facematch ~a, ~:d photos: ~,2f ms, ~:d KiB (budget ~d ms~a)~%" what count ms kib
                         budget
                         (facematch-bench-verdict ms budget)))))
        (line "arguments of the engine" (lambda () (facematch::facematch-arguments masters candidates 0.8)) 16)
        (line "ranking of a report" (lambda () (facematch::facematch-ranking report names)) 16)
        (line "words over the list" (lambda () (facematch::facematch-ranking-words report)) 1)))))

(defun facematch-bench-settle (&optional (seconds 120))
  "Take in the jobs that end until none runs, SECONDS at most; true when none runs."
  (loop with until = (+ (tuatara.bench::monotonic-seconds) seconds)
        do (tuatara.runtime:take-in-jobs)
        while (and (find-if #'tuatara.runtime:job-running-p tuatara.runtime:*jobs*)
                   (< (tuatara.bench::monotonic-seconds) until))
        do (sleep 0.005))
  (not (find-if #'tuatara.runtime:job-running-p tuatara.runtime:*jobs*)))

(defun facematch-bench-settle-list (&optional (seconds 120))
  "Take in the jobs that end until the current buffer, a rimu list, has its files listed, SECONDS at most."
  (loop with until = (+ (tuatara.bench::monotonic-seconds) seconds)
        for buffer = (tuatara.command:current-buffer)
        do (tuatara.runtime:take-in-jobs)
        until (and (tuatara.buffer:buffer-local buffer 'tuatara.defaults::rimu-listing)
                   (null (tuatara.buffer:buffer-local buffer 'tuatara.defaults::rimu-search)))
        while (< (tuatara.bench::monotonic-seconds) until)
        do (sleep 0.01))
  (facematch-bench-settle))

(defun facematch-bench-compare-steps (keys label &key here)
  "RUN-KEYS' steps starting a comparison with KEYS (C-c f f, or C-c f r with HERE), keys typed while the made-up
engine pauses, the job taken in and the frame after; printed under LABEL."
  (let ((start (list nil)) (during (list nil)) (after (list nil)) (taken-in nil))
    (append (list (lambda ()
                    (setf *facematch-bench-take-in* '() *facematch-bench-parts* '())
                    (sb-ext:gc :full t))
                  :tick)
            (speed-key-steps (list keys) start)
            (speed-key-steps (loop for k below 100 collect (if (evenp k) "C-n" "C-p")) during
                             :pause 0.03 :collect nil :before (lambda () *facematch-bench-engine-running*))
            (list (lambda ()
                    (facematch-bench-settle)
                    (setf taken-in (reduce #'max *facematch-bench-take-in* :initial-value 0)))
                  :tick)
            (speed-key-steps '("C-n") after)
            (list (lambda ()
                    (facematch-bench-keys (format nil "~a started (~a)" label keys) start 16)
                    (facematch-bench-keys (format nil "keys while the engine runs, ~a" label) during 16
                                          :p95-budget 8)
                    (format t "~&SPEED facematch ~a: the job taken in on the editor's thread in ~,1f ms ~
                              (budget 16 ms)~a~%"
                            label taken-in (facematch-bench-verdict taken-in 16))
                    (format t "~&SPEED   of which ~{~(~a~) ~,1f ms~^, ~}~%"
                            (loop for (name . ms) in (reverse *facematch-bench-parts*) append (list name ms)))
                    (facematch-bench-keys (format nil "the key after the ranking is shown, ~a" label) after 16
                                          :kib-budget 1024))
                  :tick))))

(defun facematch-bench-steps ()
  "The steps of the session (RUN-KEYS), each phase printing its SPEED lines."
  (let ((marks (list nil)) (frames (list nil)) (pages (list nil)) (hidden (list nil))
        (in-place-frames (list nil)) (in-place-pages (list nil)))
    (flet ((alternate (n a b) (loop for k below n collect (if (evenp k) a b))))
      (append
       (list (lambda ()
               (facematch-bench-settle-list)
               (format t "~&SPEED facematch the rimu list of ~:d photos is there~%" *facematch-bench-photos*))
             :tick)
       ;; a master, then every other photo marked at once
       (speed-key-steps '("g m") marks)
       (speed-key-steps '("t") marks)
       (list (lambda () (facematch-bench-keys "marking: a master (g m), then every photo toggled (t)" marks 16
                                              :kib-budget 4096))
             :tick)
       (facematch-bench-compare-steps "C-c f f" "ranked list of 10,000")
       ;; the ranked list
       (list "M-<" :tick)
       (speed-key-steps (alternate 40 "C-n" "C-p") frames)
       (speed-key-steps (alternate 20 "C-v" "M-v") pages)
       (list (lambda ()
               (facematch-bench-keys "frames in the ranked list (C-n C-p)" frames 8)
               (facematch-bench-keys "pages in the ranked list (C-v M-v)" pages 8 :kib-budget 200))
             :tick)
       ;; the ranking beside the names of the list itself, and hidden again
       (list "C-x b p h o t o s / RET" :tick)
       (facematch-bench-compare-steps "C-c f r" "ranking in the list itself" :here t)
       (speed-key-steps (alternate 40 "C-n" "C-p") in-place-frames)
       (speed-key-steps (alternate 20 "C-v" "M-v") in-place-pages)
       (speed-key-steps '("C-c f r") hidden)
       (list (lambda ()
               (facematch-bench-settle)
               (facematch-bench-keys "frames in the list with the ranking (C-n C-p)" in-place-frames 8)
               (facematch-bench-keys "pages in the list with the ranking (C-v M-v)" in-place-pages 8 :kib-budget 200)
               (facematch-bench-keys "ranking hidden again (C-c f r)" hidden 16 :kib-budget 4096))
             :tick)
       ;; the processor at rest, the list with its ranking
       (list (lambda ()
               (facematch-bench-settle)
               (sleep 2)
               (multiple-value-bind (rows total) (speed-cpu-at-rest 10)
                 (format t "~&SPEED facematch at rest over 10 s: ~,2f % of a processor~a~%" total
                         (facematch-bench-verdict total 0))
                 (loop for (name tid percent) in rows repeat 8
                       do (format t "~&SPEED   ~a (~d) ~,2f %~%" name tid percent))))
             :tick)))))

(defun facematch-bench-run ()
  "Run the session on the directory of invented photos, the made-up engine in place of the real."
  (let ((kept (fdefinition 'tuatara:run-on-copies-for-report))
        (program tuatara-user:*facematch-program*)
        (tuatara-user:*rimu-preview* nil) (tuatara-user:*rimu-details* nil)
        (tuatara-user:*rimu-dotfiles* nil) (tuatara-user:*rimu-sort* :name))
    (rimu-forget)
    ;; set, not bound: the comparison runs in a thread of its own
    (setf (fdefinition 'tuatara:run-on-copies-for-report) #'facematch-bench-engine
          tuatara-user:*facematch-program* "/bin/true")
    (sb-int:encapsulate 'tuatara:job-take-in 'bench
                        (lambda (function job)
                          (let ((t0 (tuatara.bench::monotonic-seconds)))
                            (multiple-value-prog1 (funcall function job)
                              (when (typep job 'facematch::facematch-job)
                                (push (speed-ms t0) *facematch-bench-take-in*))))))
    (facematch-bench-note-parts t)
    (unwind-protect
         (run-keys (cons (format nil "C-x d C-a C-k ~a C-j" (rimu-typed *facematch-bench-directory*))
                         (facematch-bench-steps))
                   :width 160 :height 50 :keep-history nil)
      (facematch-bench-note-parts nil)
      (sb-int:unencapsulate 'tuatara:job-take-in 'bench)
      (setf (fdefinition 'tuatara:run-on-copies-for-report) kept
            tuatara-user:*facematch-program* program))))

(let ((*print-right-margin* 100000))
  (speed-load-times "facematch" *facematch-bench-root*)
  (facematch-bench-functions)
  (facematch-bench-make-photos)
  (facematch-bench-run))

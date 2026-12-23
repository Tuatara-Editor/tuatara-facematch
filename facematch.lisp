;;;; facematch.lisp --- How probable it is that candidate photos show the person of master photos: facematch.
;;;; Copyright (C) 2026 Michael A Jones.  GPL-3.0-or-later; see LICENSE.
;;;; Needs: Tuatara 0.90.74
;;;;
;;;; A package, not part of the editor: loaded by (load-package "facematch")
;;;; in the init file. It drives the facematch engine, kept beside it in
;;;; engine/ and released as packages and AppImages: AuraFace-v1
;;;; and YuNet run by ONNX Runtime and OpenCV, its similarities made
;;;; probabilities by a curve fitted on LFW. The engine run is the file
;;;; *facematch-program* names; with none there, Tuatara fetches the AppImage
;;;; of the version :newest names only on a yes, and keeps it only when its
;;;; size and SHA-256 are the ones written below.
;;;;
;;;; Photos are chosen in rimu, its preview showing each: C-c * (rimu-mark-master)
;;;; marks a master photo of the person looked for (in any list, since masters
;;;; often stand in a directory of their own), m marks candidates as for any
;;;; operation, and C-c f f (facematch-compare) compares every master photo marked
;;;; with the candidates marked in the list, in the background. The ranking
;;;; is a rimu list of its own, *facematch*: the masters, then the candidates
;;;; the most probable first, its preview showing each, a column beside each
;;;; name giving the probability that it shows the same person, the ODNI's
;;;; words for it (Almost certain ... Almost no chance) and the similarity
;;;; behind it. C-c f r (facematch-rank-here) compares the same way, but shows
;;;; the ranking in the list itself, beside the names, the files that took no
;;;; part taken out of it, the candidates' marks taken away. Candidates are those
;;;; marked in the directory the list shows; masters may be marked anywhere.
;;;;
;;;; The photos may be evidence, so the engine runs shut in the sandbox on
;;;; private copies of them under names of its own, with no network and
;;;; nothing of yours but its own files, read only. An AppImage of it is
;;;; unpacked once, outside the sandbox (it is your own program), into the
;;;; editor's cache, and run from there read only: no run can change it for
;;;; the next.
;;;;
;;;; Photos on another machine (/ssh:HOST:/path) are read into copies here for
;;;; you alone first; the engine stays here, and nothing is written there.

(defpackage #:facematch
  (:use #:cl #:tuatara)
  (:documentation
   "How probable it is that candidate photos show the person of master photos, by the facematch engine."))

(in-package #:facematch)

;;; Settings

(define-package-setting *facematch-program* "facematch"
  "The facematch engine to run.
- a name: looked for on the PATH, where the engine's own package puts it.
- a path from / or ~: that program, anywhere, its AppImage too
  (\"~/Applications/facematch-x86_64.AppImage\")."
  :values string)

(declare-package-needs
 '("facematch" "ranks photos by how probable it is that they show a person" :required t
   :setting *facematch-program* :oldest "1.2.0" :newest "1.3.2"
   :install "get it from github.com/Tuatara-Editor/tuatara-facematch"
   :releases "https://github.com/Tuatara-Editor/tuatara-facematch"
   ;; the files of the release named by :newest, with the sums of its SHA256SUMS
   :fetch (("x86_64" "https://github.com/Tuatara-Editor/tuatara-facematch/releases/download/1.3.2/facematch-x86_64.AppImage"
            378505720 "e8a2f2e2836d683b4167eb73fcdcdf51b0868f0edce81478b9308b1488ce67ec")
           ("aarch64" "https://github.com/Tuatara-Editor/tuatara-facematch/releases/download/1.3.2/facematch-aarch64.AppImage"
            347077128 "3c4063c3de0b9b0deecaa02f7dcaea25697b822f6c629e8e196f62279bd2ae3c"))))

(define-package-setting *facematch-detection-confidence* nil
  "How sure the face detector must be for a face to count.
\\[universal-argument] \\[facematch-compare] asks for one run's.
- nil: the engine's own, 0.7.
- a number above 0 and at most 1: that confidence."
  :values (or (member nil) (number 0 1)))

(define-package-setting *facematch-seconds* 900
  "The most seconds one comparison may take before the engine is stopped.
- a time, 1 second or more: seconds, or words such as \"15m\" or \"2h\"; 900 by
  default."
  :values (seconds 1 * :whole))

;;; A comparison, in the background

(define-record (facematch-job (:include job)
                              (:constructor make-facematch-job (buffer masters candidates copies confidence here))
                              (:copier nil))
  "The photos CANDIDATES compared with the master photos MASTERS by the
engine, with CONFIDENCE for this run or NIL, a job for BUFFER. COPIES are the
files here read for them, in step with MASTERS and then CANDIDATES: the photo
itself, or the copy of one on another machine. HERE is true when
the ranking is to show in BUFFER itself, the ranked list kept in the
background. REPORT is what it said, read JSON. RANKING and GROUPS are its
ranking as FACEMATCH-RANKING gives them. FAILURE is why there is no report."
  (masters nil :documentation "The master photos FACEMATCH-JOB compares the candidates with.")
  (candidates nil :documentation "The candidate photos FACEMATCH-JOB ranks by how well they match the masters.")
  (copies nil :documentation "The files here FACEMATCH-JOB reads for its masters and then its candidates, in step.")
  (confidence nil
              :documentation "The confidence FACEMATCH-JOB was given for this run, or NIL to use the engine's own.")
  (here nil :documentation "True when the ranking of FACEMATCH-JOB is to show in its buffer itself.")
  (report nil :documentation "What the engine said to FACEMATCH-JOB, read as JSON.")
  (ranking nil :documentation "The ranking of FACEMATCH-JOB, as FACEMATCH-RANKING gives it.")
  (groups nil :documentation "The groups of the ranking of FACEMATCH-JOB, as FACEMATCH-RANKING gives them.")
  (failure nil :documentation "Why FACEMATCH-JOB has no report, or NIL when it has one."))

(define-job-words facematch-job
  :doing "Comparing faces"
  :description (format nil "Comparing ~d candidate~:p with ~d master photo~:p"
                       (length (facematch-job-candidates job)) (length (facematch-job-masters job)))
  :verb "compare the faces"
  :left-words "nothing compared")

(defun facematch-arguments (masters candidates confidence)
  "The engine's arguments comparing CANDIDATES with MASTERS, the names of
their copies as the sandbox shows them, with CONFIDENCE for the run."
  (append (loop for m in masters append (list "--master" m))
          (and confidence (list "--detection-confidence" (format nil "~,4f" (float confidence 1d0))))
          (list "--json" "--candidate")
          candidates))

(defun facematch-work (job)
  "What a comparison does: runs the engine shut in on copies of the photos
\(RUN-ON-COPIES-FOR-REPORT), and keeps its ranking, or why there is none."
  (multiple-value-bind (report names failure)
      (run-on-copies-for-report (package-program '*facematch-program*)
                                (let ((copies (facematch-job-copies job)))
                                  ;; each photo told of by its own name, wherever it is
                                  (flet ((named (photos) (loop for photo in photos collect (cons (pop copies) photo))))
                                    (list (cons "master" (named (facematch-job-masters job)))
                                          (cons "candidate" (named (facematch-job-candidates job))))))
                                (lambda (masters candidates)
                                  (facematch-arguments masters candidates (facematch-job-confidence job)))
                                :label "The engine" :seconds-setting '*facematch-seconds*
                                :memory (* 16 1024 1024 1024) :cancel (job-cancel job))
    (if (null report)
        (setf (facematch-job-failure job) failure)
        (multiple-value-bind (ranking groups) (facematch-ranking report names)
          (if (every #'null groups)
              (setf (facematch-job-failure job)
                    (format nil "Nothing compared: ~{~a~^; ~}"
                            (map 'list (lambda (e) (copies-original-names e names)) (json-items report "errors"))))
              (setf (facematch-job-report job) report
                    (facematch-job-ranking job) ranking
                    (facematch-job-groups job) (remove nil groups)))))))

;;; The ranking, in rimu

(defun facematch-ranking-cells (directory entries buffer)
  "The ranking column's texts beside ENTRIES of DIRECTORY in the rimu list
BUFFER, from the ranking that list shows: each photo's probability, the words
of the Office of the Director of National Intelligence (ODNI) and the
similarity, master for a master photo, why one was not compared, the engine's
notes on a photo after its own; nothing for a file that was not in the
comparison."
  (let ((ranking (and buffer (buffer-local buffer 'facematch-ranking))))
    (map 'simple-vector (lambda (entry) (and ranking (gethash (rimu-path directory entry) ranking))) entries)))

(defun facematch-ranking-shown-p (buffer)
  "True when the rimu list BUFFER shows the ranking column: the ranked list of a
comparison, or a list the ranking was asked for in
\(\\<rimu-mode>\\[facematch-rank-here]). Its ranking, a table of each photo's
full name to what the column shows beside it (FACEMATCH-RANKING), is then
BUFFER's own, kept by the list until another comparison is shown in it."
  (buffer-local buffer 'facematch-ranking))

(defun facematch-probability-face (percent)
  "The face a probability of PERCENT per cent is shown in: :info from 80
\(very likely and above), :warning from 45 (likely down to an even chance),
:error below."
  (cond ((>= percent 80) :info)
        ((>= percent 45) :warning)
        (t :error)))

(defun facematch-ranking-words (report)
  "The line over the ranked list saying what was compared and how."
  (let ((masters (length (json-items report "masters")))
        (agreement (json-get report "agreement"))
        (together (json-get report "agreement_probability")))
    (format nil "~d candidate~:p ranked against ~d master photo~:p~@[ (~a)~]:~@[ ~a~]~@[ finding faces by ~a~]~:[~;,~] ~
                 probabilities calibrated on ~a"
            (length (json-items report "results")) masters
            (and (realp agreement)
                 (format nil "the least alike two ~,4f alike~@[, ~,1f% one person~]~:[~;: they may not all be the ~
                              same person~]"
                         agreement (and (realp together) together) (and (realp together) (< together 50))))
            (json-text report "model") (json-text report "detector")
            (or (json-text report "model") (json-text report "detector"))
            (or (json-text report "calibration") "nothing said"))))

(defun facematch-ranking (report names)
  "The ranking of REPORT, the engine's read JSON, its copies' names taken as
their photos' (NAMES, as RUN-ON-COPIES gives them), as two values: a table of
each photo's full name to what the ranking column shows beside it, and a list
of the masters and of the candidates in ranked order, those not compared
after, as paths. What the engine noted of a master or of a photo it compared
\(a JPEG cut short, faces that could not be measured) is shown after its
cell; of a photo it did not compare, why in its place."
  (let ((ranking (make-hash-table :test 'equal)) (masters '()) (ranked '()) (left-out '()))
    (flet ((path (copy) (gethash copy names copy)))
      (loop for m across (json-items report "masters")
            do (let ((photo (path m)))
                 (push photo masters)
                 (setf (gethash photo ranking) (cons "master" :list-marked-other))))
      (loop for r across (json-items report "results")
            do (let ((photo (path (json-text r "photo")))
                     (percent (json-get r "probability"))
                     (similarity (json-get r "similarity"))
                     (faces (json-integer r "faces")))
                 (push photo ranked)
                 (setf (gethash photo ranking)
                       (list (cons (format nil "~5,1f%  ~17a" (if (realp percent) percent 0)
                                           (or (json-text r "label") ""))
                                   (facematch-probability-face (if (realp percent) percent 0)))
                             (cons (format nil "~@[ similarity ~,4f~]~@[  likeliest of ~d faces~]"
                                           (and (realp similarity) similarity) (and faces (> faces 1) faces))
                                   nil)))))
      ;; the engine's notes, as "COPY: note": after the cell of a master or of a photo compared,
      ;; and the last one, why, for a photo not compared
      (let ((notes (make-hash-table :test 'equal)))
        (loop for e across (json-items report "errors")
              do (let* ((colon (search ": " e))
                        (photo (and colon (gethash (subseq e 0 colon) names))))
                   (when photo
                     (unless (or (gethash photo ranking) (gethash photo notes)) (push photo left-out))
                     (push (one-line (subseq e (+ colon 2))) (gethash photo notes)))))
        (maphash (lambda (photo said)
                   (let ((cell (gethash photo ranking)))
                     (setf (gethash photo ranking)
                           (if cell
                               (append (if (consp (car cell)) cell (list cell))
                                       (list (cons (format nil "  ~{~a~^; ~}" (reverse said)) :warning)))
                               (cons (format nil "not compared: ~a" (first said)) :warning)))))
                 notes))
      (values ranking (list (nreverse masters) (nconc (nreverse ranked) (nreverse left-out)))))))

(defmethod job-take-in ((job facematch-job))
  "Show the ranking as a rimu list, the masters first, then the candidates
ranked, each with its ranking beside it; or say why there is none."
  (let ((report (facematch-job-report job)))
    (cond (report
           (let ((here (and (facematch-job-here job)
                            (live-buffer-p (facematch-job-buffer job))
                            (facematch-job-buffer job)))
                 (old (find-buffer "*facematch*")))
             ;; the ranked list of an earlier comparison gives way to this one's
             (when (and old (not here)) (kill-buffer old))
             (if here
                 (facematch-show-ranking-in here (facematch-job-candidates job) (facematch-job-ranking job))
                 (let ((list (rimu-show-paths (facematch-job-groups job) :name "*facematch*"
                                              :words (facematch-ranking-words report) :safe t :details nil)))
                   (setf (buffer-local list 'facematch-ranking) (facematch-job-ranking job))
                   (message "Faces compared: ~d candidate~:p ranked; the preview shows each"
                            (length (json-items report "results")))))))
          ((facematch-job-failure job) (message "~a" (facematch-job-failure job)))
          (t (message "~a" (job-ending-words job))))))

(defun facematch-show-ranking-in (buffer candidates ranking)
  "Show RANKING, a comparison's (FACEMATCH-RANKING), beside the photos of the
rimu list BUFFER, the lines of the other files taken out, as
\\<rimu-mode>\\[rimu-take-out-lines] takes them, and the marks of CANDIDATES,
the photos compared, taken away."
  (let ((directory (rimu-list-directory buffer))
        (others '()) (shown 0))
    (rimu-unmark-paths buffer candidates :only-mark #\>)
    (rimu-each-line buffer (lambda (line entry)
                             (declare (ignore line))
                             (if (gethash (rimu-path directory entry) ranking)
                                 (incf shown)
                                 (push entry others))))
    ;; only the files the ranking leaves out are taken out, those taken out before shown again
    (setf (buffer-local buffer 'facematch-ranking) ranking)
    ;; read again: a column's texts are found as the directory is read
    (rimu-take-out buffer others :reread t :only t)
    (message
     "~d photo~:p ranked here, the other lines taken out; \\<rimu-mode>\\[facematch-rank-here] shows the list as it was"
     shown)))

;;; Choosing the photos in rimu

(defun facematch-confidence (asked)
  "The detection confidence for one comparison: asked for when ASKED, else
*FACEMATCH-DETECTION-CONFIDENCE*. Refused (REFUSE) when the setting holds a
number that is not above 0 and at most 1."
  (let ((confidence (if asked
                        (read-fraction "Detection confidence for this run (~a): " 0.8)
                        *facematch-detection-confidence*)))
    (when (and confidence (not (fraction-p confidence)))
      (refuse "*facematch-detection-confidence* must be above 0 and at most 1, not ~s" confidence))
    confidence))

(defun facematch-start (here)
  "Compare the master photos marked (\\<rimu-mode>\\[rimu-mark-master], in any rimu
list) with the candidates marked (m) in the directory the current rimu list
shows, in the background; with HERE the ranking is to show in this list, else
in a list of its own. Photos on another machine are read into copies here
first (LOCAL-COPIES-LATER), kept until the comparison is over."
  (let ((buffer (current-buffer))
        (confidence-asked (prefix-argument)))
    (multiple-value-bind (masters candidates)
        ;; the marks looked for only in a rimu list
        (and (rimu-list-p buffer) (rimu-paths-marked-apart *rimu-master-mark* :files-only t :buffer buffer))
      (cond ((not (rimu-list-p buffer))
             (message "Candidates are marked in a rimu list (\\[rimu]), and compared from it"))
            ((null masters) (message "No master photo is marked: \\<rimu-mode>\\[rimu-mark-master] marks one"))
            ((null candidates)
             (message "No candidate is marked in this directory: \\<rimu-mode>\\[list-mark-entry] marks one"))
            (t (package-program '*facematch-program*)
               (let ((confidence (facematch-confidence confidence-asked)))
                 (local-copies-later
                  (append masters candidates)
                  (lambda (copies left-out)
                    (declare (ignore left-out))
                    (message "Comparing ~d candidate~:p with ~d master photo~:p..."
                             (length candidates) (length masters))
                    (start-job-thread (make-facematch-job buffer masters candidates copies confidence here)
                                      #'facematch-work :name "tuatara facematch"))
                  :buffer buffer)))))))

(define-command facematch-compare (:cursors :once)
  "Rank the candidate photos marked (m) in the directory this rimu list shows by
how probable it is that each shows the person of the master photos marked
\(\\<rimu-mode>\\[rimu-mark-master], in any list), in a rimu list of their
own, *facematch*. The list shows the masters, then the candidates, the most
probable first. Each has its probability, the words of the Office of the
Director of National Intelligence (ODNI) for it (Almost certain, Very likely,
Likely, Even chance, Unlikely, Very unlikely, Almost no chance) and the
similarity, and the preview shows each. With \\[universal-argument], asks for a
detection confidence for this run (0.8, the strict one). The engine runs shut in
the sandbox on copies of the photos, in the background; the photos are only
read. Photos on another machine (/ssh:HOST:/path) are read into copies here for
you alone first, 256 at most, and nothing is written there; the preview shows
the copies read."
  (facematch-start nil))

(define-command facematch-rank-here (:cursors :once)
  "Rank the candidates as \\[facematch-compare] does, and show the ranking in
this rimu list, beside the photos' names, the lines of the files that took
no part taken out, as \\<rimu-mode>\\[rimu-take-out-lines] takes them, the
candidates' marks taken away (\\[facematch-compare] shows the ranking in a list
of its own). With \\[universal-argument], asks for a detection confidence for
this run. Where the ranking shows already, show the list as it was instead."
  (let ((buffer (current-buffer)))
    (if (and (rimu-list-p buffer) (facematch-ranking-shown-p buffer))
        (progn (setf (buffer-local buffer 'facematch-ranking) nil)
               (rimu-take-out buffer '() :reread t :only t)
               (message "Ranking hidden"))
        (facematch-start t))))

;;; Loading

(defun install-facematch ()
  "Bind facematch's keys in rimu, and give rimu the ranking column."
  ;; under C-c f, as the one-letter keys of a list are under C-c too
  (define-keys *rimu-keymap* '(("C-c f f" facematch-compare) ("C-c f r" facematch-rank-here)))
  (label-keys *rimu-keymap* '(("C-c f" "faces")))
  (rimu-set-column :facematch #'facematch-ranking-cells :place :before :shown 'facematch-ranking-shown-p
                   :documentation "The ranking of the last comparison of faces (facematch).")
  (commands-for-mode 'rimu-mode "a rimu list, with the facematch package" 'facematch-compare 'facematch-rank-here))

(install-facematch)

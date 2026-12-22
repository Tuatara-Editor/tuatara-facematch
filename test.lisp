;;;; test.lisp --- The facematch package: candidates ranked by probability, chosen by marks in rimu.
;;;; Copyright (C) 2026 Michael A Jones.  GPL-3.0-or-later; see LICENSE.

(in-package #:tuatara.tests)

(defparameter *facematch-test-root* (make-pathname :name nil :type nil :defaults *load-truename*)
  "The package's directory, where its source and its engine's are.")

(define-test facematch
  :description "The facematch package: master photos marked M in rimu (in any list), candidates marked as for any operation; the engine run shut in on private copies named so that no photo's name or directory reaches it; the ranking shown with the photos' own paths, each with its probability and the ODNI's words, coloured.")

(defun facematch-stand-in (dir given)
  "Write in DIR a stand-in for the engine: it fails unless it sees the first
master's copy and does not see GIVEN, the directory of the photos, then prints a
ranking naming the copies, with its arguments; its path."
  (let ((path (namestring (merge-pathnames "engine/facematch" dir))))
    (ensure-directories-exist path)
    (alexandria:write-string-into-file
     (format nil "#!/bin/sh
[ -f /tmp/files/master-1.jpg ] || { echo 'no copy of /tmp/files/master-1.jpg' >&2; exit 1; }
[ -e '~a' ] && { echo 'the photos directory is seen' >&2; exit 1; }
printf '{\"masters\":[\"/tmp/files/master-1.jpg\"],\"model\":\"AuraFace-v1\",\"detector\":\"YuNet 2023mar\",\"calibration\":\"LFW, 6000 labelled pairs at even odds\",'
printf '\"results\":[{\"photo\":\"/tmp/files/candidate-2.jpg\",\"faces\":1,\"similarity\":0.61,\"probability\":97.2,\"label\":\"Almost certain\"},'
printf '{\"photo\":\"/tmp/files/candidate-1.png\",\"faces\":3,\"similarity\":0.05,\"probability\":3.1,\"label\":\"Almost no chance\"}],'
printf '\"errors\":[],\"arguments\":\"%s\"}\\n' \"$*\"
" (string-right-trim "/" (namestring given)))
     path :if-exists :supersede)
    (sb-posix:chmod path #o755)
    path))

(defun facematch-listed (name &optional (tries 1000))
  "A turn waiting, without holding up the editor, until the rimu list called
NAME is there and has its files listed, or TRIES turns have gone."
  (lambda ()
    (let ((list (tuatara.buffer:find-buffer name)))
      (unless (or (<= tries 1)
                  (and list (tuatara.buffer:buffer-local list 'tuatara.defaults::rimu-listing)
                       (null (tuatara.buffer:buffer-local list 'tuatara.defaults::rimu-search))))
        (sleep 0.01)
        (tuatara.frontend.fake:fake-queue-event (tuatara.command:editor-frontend tuatara.command:*editor*)
                                                 (facematch-listed name (1- tries)))))))

(defun waiting-until (test &key then (tries 1000))
  "A turn waiting, without holding up the editor, until TEST, a function of
no arguments, gives true, or TRIES turns have gone; then THEN is queued, keys
and turns as QUEUE-TEST-KEYS takes them, so that they come only after it."
  (lambda ()
    (let ((frontend (tuatara.command:editor-frontend tuatara.command:*editor*)))
      (cond ((and (> tries 1) (not (funcall test)))
             (sleep 0.01)
             (tuatara.frontend.fake:fake-queue-event frontend (waiting-until test :then then :tries (1- tries))))
            (then (queue-test-keys frontend then))))))

(defun facematch-done ()
  "A turn waiting, without holding up the editor, until no comparison of faces runs."
  (waiting-until (lambda () (not (find-if #'facematch::facematch-job-p tuatara.runtime:*jobs*)))))

(define-test (facematch marked-in-rimu)
  (with-test-directory (dir)
    (let* ((given (merge-pathnames "case/" dir))
           (program tuatara-user:*facematch-program*))
      (dolist (name '("alice-rotorua.jpg" "crowd *.png" "zed.jpg"))
        (let ((path (concatenate 'string (namestring given) name)))
          (tuatara.io:ensure-directories path)
          (tuatara.io:replace-file path "not really a picture")))
      (unless (eq :ready (tuatara.io:sandbox-status))
        (skip "no sandbox here"))
      ;; set, not bound: the comparison runs in a thread of its own
      (setf tuatara-user:*facematch-program* (facematch-stand-in dir given))
      ;; g m marks the master, m the candidates, C-c f f ranks them in a rimu list of their own
      (tuatara.io:replace-file (concatenate 'string (namestring given) "notes.txt") "not in the comparison")
      (unwind-protect
           (let ((f (rimu-session given (list "g f a l i c e RET g m g f c r o w d RET m g f z e d RET m C-c f f"
                                              (facematch-listed "*facematch*") :tick)
                                  :width 160 :height 30)))
             (let* ((ranking (tuatara.buffer:find-buffer "*facematch*"))
                    (lines (and ranking
                                (uiop:split-string (tuatara.buffer:buffer-string ranking) :separator '(#\Newline))))
                    (master (position-if (lambda (l) (search "alice-rotorua.jpg" l)) lines))
                    (first (position-if (lambda (l) (search "zed.jpg" l)) lines))
                    (second (position-if (lambda (l) (search "crowd *.png" l)) lines)))
               (true ranking "~a" (let ((m (tuatara.buffer:find-buffer "*Messages*")))
                                    (and m (tuatara.buffer:buffer-string m))))
               (true (tuatara.defaults::rimu-list-p ranking))
               (true (tuatara.io:safe-visit-p ranking))
               ;; the masters first, then a line apart, the candidates ranked, each with its ranking beside it
               (true (and master first second (< master first second)) "~{~a~%~}" lines)
               (true (search "master" (nth master lines)))
               (true (search "97.2%  Almost certain" (nth first lines)))
               (true (search "similarity 0.6100" (nth first lines)))
               (true (search "3.1%  Almost no chance" (nth second lines)))
               (true (search "likeliest of 3 faces" (nth second lines)))
               (false (find-if (lambda (l) (search "notes.txt" l)) lines))
               (true (tuatara.frontend.fake:fake-frame-showing f "2 candidates ranked against 1 master photo"))
               (true (tuatara.frontend.fake:fake-frame-showing f "probabilities calibrated on LFW"))
               (false (find-if (lambda (l) (search "/tmp/files" l)) lines))))
        (setf tuatara-user:*facematch-program* program))
      ;; C-c f r: the same comparison, the ranking shown in the case directory's own list beside the
      ;; names, the other lines taken out, no ranked list made; C-c f r again, back
      (setf tuatara-user:*facematch-program* (facematch-stand-in dir given))
      (unwind-protect
           (progn
             (multiple-value-bind (f editor)
                 (rimu-session given (list "g f a l i c e RET g m g f c r o w d RET m g f z e d RET m C-c f r"
                                           (facematch-done) :tick :tick)
                               :width 160 :height 30)
               (let ((lines (rimu-lines editor)))
                 (true (find-if (lambda (l) (and (search "zed.jpg" l)
                                                 (search "97.2%  Almost certain" l)
                                                 (search "similarity 0.6100" l)))
                                lines)
                       "~{~a~%~}" lines)
                 (true (find-if (lambda (l) (and (search "alice-rotorua.jpg" l) (search "master" l))) lines))
                 (false (find-if (lambda (l) (search "notes.txt" l)) lines))
                 ;; the candidates unmarked, the master's M kept
                 (false (find-if (lambda (l) (uiop:string-prefix-p "> " l)) lines))
                 (true (find-if (lambda (l) (and (uiop:string-prefix-p "M " l) (search "alice-rotorua.jpg" l))) lines)))
               (true (tuatara.frontend.fake:fake-frame-showing f "3 photos ranked here, the other lines taken out"))
               ;; no ranked list made: that is C-c f f's
               (false (tuatara.buffer:find-buffer "*facematch*")))
             (multiple-value-bind (f editor)
                 (rimu-session given (list "g f a l i c e RET g m g f z e d RET m C-c f r"
                                           ;; the comparison done and its ranking shown before it is hidden again
                                           (waiting-until
                                            (lambda ()
                                              (and (not (find-if #'facematch::facematch-job-p tuatara.runtime:*jobs*))
                                                   (search "ranked here"
                                                           (or (tuatara.command:editor-message tuatara.command:*editor*)
                                                               ""))))
                                            :then (list "C-c f r"
                                                        ;; and the list laid out again
                                                        (waiting-until
                                                         (lambda ()
                                                           (search "notes.txt"
                                                                   (tuatara.buffer:buffer-string
                                                                    (tuatara.defaults::current-buffer))))))))
                               :width 160 :height 30)
               (declare (ignore f))
               (let ((lines (rimu-lines editor)))
                 (true (find-if (lambda (l) (search "notes.txt" l)) lines)
                       "~a~%~{~a~%~}" (tuatara.command:editor-message editor) lines)
                 (false (find-if (lambda (l) (search "Almost certain" l)) lines))))
             ;; candidates are those marked in the directory shown: one kept marked elsewhere is not taken
             (tuatara.io:ensure-directories (concatenate 'string (namestring given) "other/x.jpg"))
             (tuatara.io:replace-file (concatenate 'string (namestring given) "other/x.jpg") "not really a picture")
             (let ((f (rimu-session given
                                    (list "g f o t h e r RET RET g f x RET m h g f a l i c e RET g m g f z e d RET m C-c f f")
                                    :width 160 :height 30)))
               (true (tuatara.frontend.fake:fake-frame-showing f "Comparing 1 candidate with 1 master photo"))))
        (setf tuatara-user:*facematch-program* program)))))

(define-test (facematch photos-on-another-machine)
  ;; a master here and candidates there, named by where they are, the preview's copies kept; both there, ranked in
  ;; the list of the directory there; one gone there named, and nothing compared
  (if (null (sftp-server-program))
      (skip "no sftp-server here" (true nil))
      (with-stand-in-sftp (dir log)
        (let* ((given (namestring (merge-pathnames "case/" dir)))
               (here (namestring (merge-pathnames "mine/" dir)))
               (far (concatenate 'string "/ssh:box:" given))
               (program tuatara-user:*facematch-program*))
          (unless (eq :ready (tuatara.io:sandbox-status))
            (skip "no sandbox here"))
          (dolist (path (list (concatenate 'string here "alice.jpg") (concatenate 'string given "alice.jpg")
                              (concatenate 'string given "crowd.png") (concatenate 'string given "zed.jpg")
                              (concatenate 'string given "notes.txt")))
            (tuatara.io:ensure-directories path)
            (tuatara.io:replace-file path "not really a picture"))
          (flet ((listed (directory)
                   ;; the directory's list shown, its files read
                   (list :until (let ((asked nil))
                                  (lambda ()
                                    (unless asked
                                      (setf asked t)
                                      (tuatara.defaults::rimu-show-directory directory))
                                    (and (search "alice.jpg" (tuatara.buffer:buffer-string
                                                              (tuatara.defaults::current-buffer)))
                                         (equal directory (tuatara.defaults::rimu-list-directory
                                                           (tuatara.defaults::current-buffer))))))))
                 (kill-lists ()
                   (dolist (buffer (copy-list tuatara.buffer:*buffers*))
                     (when (tuatara.defaults::rimu-list-p buffer) (tuatara.buffer:kill-buffer buffer)))))
            (setf tuatara-user:*facematch-program* (facematch-stand-in dir (pathname given)))
            (unwind-protect
                 (progn
                   (remote-session (listed here) "g f a l i c e RET g m"
                                   (listed far) "C-n m C-n m C-c f f"
                                   (given-list-read "*facematch*"))
                   (let* ((list (tuatara.buffer:find-buffer "*facematch*"))
                          (lines (and list (uiop:split-string (tuatara.buffer:buffer-string list)
                                                              :separator '(#\Newline)))))
                     (true list)
                     (flet ((line (&rest parts)
                              (position-if (lambda (line) (every (lambda (part) (search part line)) parts)) lines)))
                       (let ((master (line "master " (concatenate 'string (subseq here 1) "alice.jpg")))
                             (first (line "97.2%" (concatenate 'string (subseq far 1) "zed.jpg")))
                             (second (line "3.1%" (concatenate 'string (subseq far 1) "crowd.png"))))
                         (true (and master first second (< master first second)) "~{~a~%~}" lines))))
                   (kill-lists)
                   (remote-session (listed far) "C-c * m C-n m C-c f r"
                                   (list :until (lambda ()
                                                  (search "97.2%" (tuatara.buffer:buffer-string
                                                                   (tuatara.defaults::current-buffer))))))
                   (let ((shown (tuatara.buffer:buffer-string (remote-rimu-buffer))))
                     (true (search "similarity 0.6100" shown) "~a" shown)
                     (false (search "notes.txt" shown) "~a" shown))
                   (false (tuatara.buffer:find-buffer "*facematch*"))
                   (kill-lists)
                   (let* ((said "")
                          (f (remote-session (listed far) "g m C-n C-n m"
                                             (list :until (lambda ()
                                                            (delete-file (concatenate 'string given "zed.jpg"))
                                                            t))
                                             "C-c f f"
                                             (list :until (lambda ()
                                                            (setf said (or (tuatara.command:editor-message
                                                                            tuatara.command:*editor*)
                                                                           ""))
                                                            (search "is not there" said))))))
                     ;; the echo row cuts a long message, so the whole is read from the editor
                     (true (tuatara.frontend.fake:fake-frame-showing f "zed.jpg"))
                     (true (search "zed.jpg is not there" said))
                     (false (tuatara.buffer:find-buffer "*facematch*"))))
              (setf tuatara-user:*facematch-program* program)
              (kill-lists)))))))

(define-test (facematch arguments)
  ;; the engine's arguments: each master, the run's confidence, then the candidates
  (is equal '("--master" "/tmp/files/master-1.jpg" "--master" "/tmp/files/master-2.png" "--detection-confidence" "0.8000"
              "--json" "--candidate" "/tmp/files/candidate-1.jpg")
        (facematch::facematch-arguments '("/tmp/files/master-1.jpg" "/tmp/files/master-2.png")
                                        '("/tmp/files/candidate-1.jpg") 0.8)))

(define-test (facematch confidence-of-0-refused)
  ;; a setting of 0, which its description takes, refused in words when a comparison begins
  (let ((tuatara-user:*facematch-detection-confidence* 0))
    (fail (facematch::facematch-confidence nil) 'tuatara:refusal))
  (let ((tuatara-user:*facematch-detection-confidence* 0.5))
    (is = 0.5 (facematch::facematch-confidence nil))))

(define-test (facematch engine-missing-says-where)
  ;; with no engine, what a comparison says is where it is got
  (let ((program tuatara-user:*facematch-program*))
    (unwind-protect
         (progn (setf tuatara-user:*facematch-program* "no-such-facematch")
                (true (search "get it from github.com/Tuatara-Editor/tuatara-facematch"
                              (handler-case (tuatara:package-program 'tuatara-user:*facematch-program*)
                                (tuatara:refusal (r) (princ-to-string r))))))
      (setf tuatara-user:*facematch-program* program))))

(define-test (facematch engine-named-is-out)
  ;; the newest engine the package names is no newer than the one kept beside it, so that it can be had
  (flet ((version-in (file pattern)
           (cl-ppcre:register-groups-bind (version)
               (pattern (alexandria:read-file-into-string (merge-pathnames file *facematch-test-root*)))
             (tuatara.text:software-version-numbers version))))
    (true (tuatara.text:software-version-at-least-p
           (version-in "engine/facematch.py" "(?m)^VERSION = \"([0-9.]+)\"")
           (version-in "facematch.lisp" ":newest \"([0-9.]+)\"")))))

(define-test (facematch ranking-read)
  ;; the masters first, then the candidates ranked, one not compared after them with why, each once
  (let ((names (make-hash-table :test 'equal))
        (report (tuatara.text:json-read "{\"masters\":[\"/tmp/files/master-1.jpg\"],
\"results\":[{\"photo\":\"/tmp/files/candidate-2.jpg\",\"probability\":60.0,\"label\":\"Likely\"}],
\"errors\":[\"/tmp/files/candidate-1.png: no face found\",\"/tmp/files/candidate-1.png: still none\",\"/tmp/files/master-1.jpg: two faces\"]}")))
    (setf (gethash "/tmp/files/master-1.jpg" names) "/case/alice-rotorua.jpg"
          (gethash "/tmp/files/candidate-1.png" names) "/case/crowd.png"
          (gethash "/tmp/files/candidate-2.jpg" names) "/case/zed.jpg")
      (multiple-value-bind (ranking groups) (facematch::facematch-ranking report names)
      (is equal '(("/case/alice-rotorua.jpg") ("/case/zed.jpg" "/case/crowd.png")) groups)
      (is string= "not compared: still none" (car (gethash "/case/crowd.png" ranking)))
      (is string= "master" (car (first (gethash "/case/alice-rotorua.jpg" ranking))))
      (is string= "  two faces" (car (second (gethash "/case/alice-rotorua.jpg" ranking))))
      (true (search "60.0%  Likely" (car (first (gethash "/case/zed.jpg" ranking))))))))

(define-test (facematch ranking-notes-keep-the-comparison)
  ;; a note on a photo that was compared, or on a master, is shown after its cell, never in its place
  (let ((names (make-hash-table :test 'equal))
        (report (tuatara.text:json-read "{\"masters\":[\"/tmp/files/master-1.jpg\"],
\"results\":[{\"photo\":\"/tmp/files/candidate-1.jpg\",\"probability\":91.5,\"label\":\"Very likely\",
\"similarity\":0.61,\"faces\":1}],
\"errors\":[\"/tmp/files/master-1.jpg: 2 faces in this master photo; the largest taken\",
\"/tmp/files/candidate-1.jpg: the picture data ends early\"]}")))
    (setf (gethash "/tmp/files/master-1.jpg" names) "/case/alice.jpg"
          (gethash "/tmp/files/candidate-1.jpg" names) "/case/cut.jpg")
    (multiple-value-bind (ranking groups) (facematch::facematch-ranking report names)
      (is equal '(("/case/alice.jpg") ("/case/cut.jpg")) groups)
      (let ((cut (gethash "/case/cut.jpg" ranking))
            (master (gethash "/case/alice.jpg" ranking)))
        (true (consp (first cut)) "~s" cut)
        (true (search "91.5%  Very likely" (car (first cut))) "~s" cut)
        (true (find-if (lambda (part) (search "the picture data ends early" (car part))) cut) "~s" cut)
        (false (find-if (lambda (part) (search "not compared" (car part))) cut) "~s" cut)
        (true (consp (first master)) "~s" master)
        (is string= "master" (car (first master)))
        (true (find-if (lambda (part) (search "the largest taken" (car part))) master) "~s" master)))))

(define-test (facematch ranking-kept-by-its-list)
  ;; two lists ranked by two comparisons each show their own, and a list ranked by none shows nothing
  (with-test-directory (dir)
    (tuatara.io:replace-file (concatenate 'string (namestring dir) "zed.jpg") "not really a picture")
    (let* ((directory (tuatara.io:native dir))
           (entries (tuatara.defaults::rimu-listing-entries (tuatara.defaults::rimu-read directory)))
           (zed (position "zed.jpg" entries :key #'tuatara.io:listed-name :test #'string=))
           (first (tuatara.buffer:make-buffer "facematch-first"))
           (second (tuatara.buffer:make-buffer "facematch-second"))
           (plain (tuatara.buffer:make-buffer "facematch-plain")))
      (unwind-protect
           (flet ((ranking (text)
                    (let ((table (make-hash-table :test 'equal)))
                      (setf (gethash (concatenate 'string directory "zed.jpg") table) text)
                      table)))
             (setf (tuatara.buffer:buffer-local first 'facematch::facematch-ranking) (ranking "first")
                   (tuatara.buffer:buffer-local second 'facematch::facematch-ranking) (ranking "second"))
             (is string= "first" (aref (facematch::facematch-ranking-cells directory entries first) zed))
             (is string= "second" (aref (facematch::facematch-ranking-cells directory entries second) zed))
             (false (aref (facematch::facematch-ranking-cells directory entries plain) zed))
             (false (aref (facematch::facematch-ranking-cells directory entries nil) zed)))
        (mapc #'tuatara.buffer:kill-buffer (list first second plain))))))

(define-test (facematch ranking-words-say-what-is-given)
  ;; an agreement without its probability says no percentage, never NIL%
  (let ((words (facematch::facematch-ranking-words
                (tuatara.text:json-read "{\"masters\":[\"a\",\"b\"],\"results\":[],\"agreement\":0.5}"))))
    (true (search "the least alike two 0.5000 alike)" words) "~a" words)
    (false (search "NIL" words)))
  (true (search "0.5000 alike, 40.0% one person: they may not all be the same person"
                (facematch::facematch-ranking-words
                 (tuatara.text:json-read
                  "{\"masters\":[\"a\",\"b\"],\"results\":[],\"agreement\":0.5,\"agreement_probability\":40}")))))

(define-test (facematch ranking-words-without-a-model)
  ;; an engine naming no model or detector leaves no stray colon or comma
  (let ((words (facematch::facematch-ranking-words
                (tuatara.text:json-read "{\"masters\":[\"a\"],\"results\":[],\"calibration\":\"LFW\"}"))))
    (true (search "1 master photo: probabilities calibrated on LFW" words) "~a" words))
  (let ((words (facematch::facematch-ranking-words
                (tuatara.text:json-read
                 "{\"masters\":[\"a\"],\"results\":[],\"model\":\"M\",\"detector\":\"D\",\"calibration\":\"LFW\"}"))))
    (true (search "1 master photo: M finding faces by D, probabilities calibrated on LFW" words) "~a" words)))

(define-test (facematch probability-colours-its-own)
  ;; the faces of the probability column are the package's choice, not the editor's
  (let ((face (find-symbol "FACEMATCH-PROBABILITY-FACE" "FACEMATCH")))
    (true (and face (eq (symbol-package face) (find-package "FACEMATCH"))))
    (is equal '(:info :warning :warning :error) (mapcar face '(97.2 79.9 45 44.9)))))

(define-test (facematch readers-documented)
  (true (search "master photos" (documentation 'facematch::facematch-job-masters 'function)))
  (true (search "no report" (documentation 'facematch::facematch-job-failure 'function))))

(define-test (facematch facematch-fetched-from-the-release-named)
  ;; what is fetched is of the version :newest names, for both processors
  (let* ((source (alexandria:read-file-into-string (merge-pathnames "facematch.lisp" *facematch-test-root*)))
         (newest (cl-ppcre:register-groups-bind (version) (":newest \"([0-9.]+)\"" source) version))
         (addresses (cl-ppcre:all-matches-as-strings "https://\\S+/releases/download/[^\"]+" source)))
    (is = 2 (length addresses))
    (dolist (address addresses)
      (true (search (format nil "/releases/download/~a/" newest) address) "~a" address))
    (loop for processor in '("x86_64" "aarch64") for address in addresses
          do (true (search processor address) "~a" address))))

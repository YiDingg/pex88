; ===========================================================================
; PEX88 Virtuoso menu
; Load it from a workspace .cdsinit (never ~/.cdsinit) with:
;   load("/opt/pex88/current/skill/pex88_menu.il")
; Adds a "PEX88" menu to the CIW, schematic and layout windows. It reads the current
; cell and opens the prefilled web page. GDS/CDL export starts only when the
; user clicks "Extract GDS / CDL" in that page.
; ===========================================================================

(setq pex88ToolRoot (or (getShellEnvVar "PEX88_TOOL_ROOT")
                        "/opt/pex88/current"))
; Per-user state lives in ~/.pex88 (override: PEX88_HOME).
(setq pex88StateDir
  (strcat (or (getShellEnvVar "PEX88_HOME")
              (strcat (or (getShellEnvVar "HOME") "") "/.pex88"))
          "/run"))
(setq pex88LogFile (strcat pex88StateDir "/../logs/launch.log"))
(setq pex88Version "0.9.12")
(setq pex88Release "2026.12.17")

(procedure (pex88Status msg)
  (printf "%s\n" msg)
  (errset (hiDisplayStatus msg))
)

(procedure (pex88OpenForm)
  (let (cv lib cell view cdslib vdef)
    (setq cv (or (geGetEditCellView) (geGetWindowCellView)))
    (if (null cv)
      (pex88Status "PEX88: open a layout or schematic first, then use the PEX88 menu.")
      (progn
        (setq lib cv->libName)
        (setq cell cv->cellName)
        (setq view cv->viewName)
        ; GDS export needs a layout view; a schematic window must not
        ; be handed to strmout, which would produce an empty GDS.
        (setq vdef (if (ddGetObj lib cell "layout") "layout" view))
        (setq cdslib (strcat (or (and (fboundp 'getWorkingDir) (getWorkingDir))
                                 (getShellEnvVar "PWD") ".") "/cds.lib"))
        (setq pex88Form
          (hiCreateAppForm
            ?name 'pex88Form
            ?formTitle "PEX88 - multi-process PEX"
            ?fields list(
              hiCreateStringField(?name 'lib ?prompt "Library" ?value lib ?editable nil)
              hiCreateStringField(?name 'cell ?prompt "Cell" ?value cell ?editable nil)
              hiCreateStringField(?name 'view ?prompt "View" ?value vdef ?editable nil)
              hiCreateStringField(?name 'cdslib ?prompt "cds.lib" ?value cdslib)
              hiCreateCyclicField(?name 'tech ?prompt "Technology"
                ?choices list("auto" "gf45" "t28" "t12" "gf22")
                ?value "auto")
              hiCreateStringField(?name 'outroot ?prompt "Output root"
                ?value (strcat "/work/" (or (getShellEnvVar "USER") "") "/PEX88"))
            )
            ?buttonLayout 'OKCancel
            ?callback "pex88FormCallback()"
          ))
        (hiDisplayForm pex88Form)
      )
    )
  )
)

; Reprint the full banner every time the page is opened, so the CIW always
; carries the library/cell/paths of the page that is currently in front of you.
(procedure (pex88PrintBlock lib cell view cdslib outroot)
  (printf "\n")
  (printf "============================================================\n")
  (printf "PEX88 v%s %s | PEX88 multi-process extraction\n" pex88Version pex88Release)
  (printf "Opened: %s\n" (getCurrentTime))
  (printf "  library  : %s\n" lib)
  (printf "  cell     : %s\n" cell)
  (printf "  view     : %s\n" view)
  (printf "  cds.lib  : %s\n" cdslib)
  (printf "  out root : %s\n" outroot)
  (printf "  URL      : see the READY block below (port and token are per user)\n")
  (printf "  note     : click Extract GDS / CDL in the page, then Start extraction\n")
  (printf "============================================================\n")
)

(procedure (pex88FormCallback)
  (let (lib cell view cdslib outroot tech script cmd sch)
    (setq lib pex88Form->lib->value)
    (setq cell pex88Form->cell->value)
    (setq view pex88Form->view->value)
    (setq cdslib pex88Form->cdslib->value)
    (setq tech (or (and pex88Form->tech pex88Form->tech->value) "auto"))
    (setq outroot pex88Form->outroot->value)
    (setq sch (car (errset (ddGetObj lib cell "schematic") t)))
    ; Do not call hiFormDone here: it is equivalent to pressing OK and would
    ; re-enter this callback, causing infinite recursion.
    (if (null sch)
      (pex88Status "PEX88: this cell has no schematic view; CDL cannot be generated. Use a cell with a schematic, or provide CDL on the web page.")
      (progn
        (setq script (strcat pex88ToolRoot "/skill/pex88_launch.sh"))
        (setq cmd (strcat "nohup bash '" script "' '" lib "' '" cell "' '" view "' '"
                          cdslib "' '" outroot "' '" tech "' </dev/null >/dev/null 2>&1 &"))
        (setq pex88WatchCount 0)
        (setq pex88LastState "")
        (errset (deleteFile (strcat pex88StateDir "/ciw.txt")))
        (sh cmd)
        (pex88PrintBlock lib cell view cdslib outroot)
        (pex88Status "PEX88: opening the prefilled page; click Extract GDS / CDL there.")
        (hiRegTimer "pex88WatchStatus()" 2)
      )
    )
  )
)

(unless (boundp 'pex88WatchCount)
  (setq pex88WatchCount 0)
)
(unless (boundp 'pex88LastState)
  (setq pex88LastState "")
)

(procedure (pex88WatchStatus)
  (prog (p line state lines)
    (setq state "")
    (setq lines nil)
    (when (setq p (infile (strcat pex88StateDir "/ciw.txt")))
      (setq state (gets state p))
      (when state
        (setq state (car (parseString state "\n")))
      )
      (while (setq line (gets line p))
        (setq line (car (parseString line "\n")))
        (setq lines (cons line lines))
      )
      (close p)
    )
    (cond
      ((or (null state) (equal state ""))
       (setq pex88WatchCount (add1 pex88WatchCount))
       (if (lessp pex88WatchCount 60)
         (hiRegTimer "pex88WatchStatus()" 2)
         (pex88Status (strcat "PEX88: no status from the launcher; see " pex88LogFile))
       )
      )
      ((equal state "STATE=RUNNING")
       (unless (equal state pex88LastState)
         (setq pex88LastState state)
         (foreach line (reverse lines)
           (printf "%s\n" line)
         )
       )
       (setq pex88WatchCount (add1 pex88WatchCount))
       (if (lessp pex88WatchCount 60)
         (hiRegTimer "pex88WatchStatus()" 2)
         (pex88Status (strcat "PEX88: no status from the launcher; see " pex88LogFile))
       )
      )
      (t
       (unless (equal state pex88LastState)
         (setq pex88LastState state)
         (foreach line (reverse lines)
           (printf "%s\n" line)
         )
       )
      )
    )
  )
)

(procedure (pex88CiwWindow)
  (if (fboundp 'hiGetCIWindow) (hiGetCIWindow) nil)
)

(procedure (pex88CurrentWindow)
  (if (fboundp 'hiGetCurrentWindow) (hiGetCurrentWindow) nil)
)

(procedure (pex88InsertMenu win)
  (when (and win (fboundp 'hiInsertBannerMenu))
    (let (menus)
      (setq menus (if (fboundp 'hiGetBannerMenus) (hiGetBannerMenus win) nil))
      (unless (or (member 'pex88Menu menus) (member pex88Menu menus))
        (if (car (errset (hiInsertBannerMenu win pex88Menu (length menus)) t))
          (printf "PEX88: menu inserted into window %L\n" win)
          (printf "PEX88: WARNING hiInsertBannerMenu failed for window %L\n" win)
        )
      )
    )
  )
)

(procedure (pex88InstallCiwMenu)
  (pex88InsertMenu (pex88CiwWindow))
)

; Insert the menu; the 2 s window poller retries if the banner is not ready.
(procedure (pex88ScheduleMenu win)
  (pex88InsertMenu win)
)

; Post-install trigger. Use @rest so the trigger may be called with zero or
; one argument (IC25.1 calls it with a DPL carrying 'window; some view types
; pass nothing).
(procedure pex88PostInstall(@rest callArgs)
  (let (arg win)
    (setq arg (car callArgs))
    (when (and arg (listp arg) arg->window)
      (errset (printf "PEX88: post-install %L window=%L\n" arg->viewType arg->window) t)
    )
    (setq win
      (cond
        ((integerp arg) arg)
        ((and arg (listp arg) arg->window) arg->window)
        (t nil)
      )
    )
    (unless (windowp win)
      (setq win (pex88CurrentWindow))
    )
    (when (windowp win)
      (pex88ScheduleMenu win)
    )
  )
)

; Register one trigger per view type. Skip when the same trigger is already
; installed, and report failures instead of hiding them in errset.
(procedure (pex88RegisterMenus)
  (foreach vt '("schematic" "schematicXL" "analogArtist-schematic"
                "maskLayout" "maskLayoutXL" "maskLayoutEXL" "maskLayoutGXL")
    (let (info)
      (setq info (car (errset (deGetAppInfo vt) t)))
      (cond
        ((null info)
          (printf "PEX88: view type %s not available; menu not registered
" vt))
        ((member 'pex88PostInstall info->userPostInstallTrigList)
          nil)
        ((car (errset (deRegUserTriggers vt nil nil 'pex88PostInstall) t))
          (printf "PEX88: menu trigger registered for %s\n" vt))
        (t
          (printf "PEX88: WARNING failed to register menu for %s\n" vt))
      )
    )
  )
)

; Fallback: IC25.1 does not always call the user post-install trigger, so
; scan open windows every 2 s and insert the menu into any design window.
(procedure (pex88IsDesignWindow win)
  (and (windowp win)
       (fboundp 'hiGetWindowCellView)
       (car (errset (hiGetWindowCellView win) t))
  )
)

(procedure (pex88WatchWindows)
  (setq pex88WatchActive t)
  (let (wins)
    (setq wins (car (errset (hiGetWindowList) t)))
    (foreach win wins
      (when (pex88IsDesignWindow win)
        (pex88InsertMenu win)
      )
    )
  )
  (errset (hiRegTimer "pex88WatchWindows()" 2) t)
)

; Rebuild the menu on every load to clear any partial state from an earlier load.
(when (boundp 'pex88Menu)
  (setq pex88Menu nil)
)
(setq pex88Menu
  (hiCreateMenu 'pex88Menu "PEX88"
    list(hiCreateMenuItem(?name 'pex88RunItem
          ?itemText "Run PEX88..."
          ?callback "pex88OpenForm()"))))

(pex88InstallCiwMenu)
(let (cur)
  (setq cur (pex88CurrentWindow))
  (when cur (pex88InsertMenu cur))
)
; The CIW may become ready after .cdsinit; retry the insertion after 2 seconds.
(errset (hiRegTimer "pex88InstallCiwMenu()" 2))
(unless (boundp 'pex88WatchActive)
  (setq pex88WatchActive nil)
)
(unless pex88WatchActive
  (setq pex88WatchActive t)
  (errset (hiRegTimer "pex88WatchWindows()" 2) t)
)

(pex88RegisterMenus)

(printf "\n")
(printf "============================================================\n")
(printf "PEX88 v%s %s | PEX88 multi-process extraction\n" pex88Version pex88Release)
(printf "Loaded: %s\n" (getCurrentTime))
(printf "Menu: CIW + schematic + layout | CLI: pex88 | Web: per-user port (run: pex88 url)\n")
(printf "Tool root: %s\n" pex88ToolRoot)
(printf "============================================================\n")

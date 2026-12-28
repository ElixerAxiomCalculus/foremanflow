; An update runs the uninstaller of the version before with /UPDATE and must not touch anything here.
!macro FF_DATA_ROOT
  ReadEnvStr $R0 "FOREMANFLOW_DATA_DIR"
  ${If} $R0 == ""
    StrCpy $R0 "$LOCALAPPDATA\ForemanFlowData"
  ${EndIf}
!macroend

; Folders that ForemanFlow made and can fetch again. Nothing of the user is in them.
!macro FF_REMOVE_PARTS folder
  RMDir /r "\\?\${folder}\runtime"
  RMDir /r "\\?\${folder}\python"
  RMDir /r "\\?\${folder}\models"
  RMDir /r "\\?\${folder}\cache"
!macroend

!macro NSIS_HOOK_POSTUNINSTALL
  ${If} $UpdateMode <> 1
    !insertmacro FF_DATA_ROOT
    ; Another drive, chosen in the guide. Only a folder with our own name is touched.
    ${If} ${FileExists} "$R0\parts.txt"
      FileOpen $R1 "$R0\parts.txt" r
      FileReadUTF16LE $R1 $R2
      FileClose $R1
      StrCpy $R3 $R2 "" -17
      ${If} $R3 == "\ForemanFlowParts"
        !insertmacro FF_REMOVE_PARTS "$R2"
        RMDir "$R2"
      ${EndIf}
      Delete "$R0\parts.txt"
    ${EndIf}
    !insertmacro FF_REMOVE_PARTS "$R0"
    RMDir /r "\\?\$R0\previous"
    Delete "$R0\good.json"
    ; Companies, runs and keys stay, unless the user ticked the box.
    ${If} $DeleteAppDataCheckboxState = 1
      RMDir /r "\\?\$R0\user"
    ${EndIf}
    RMDir "$R0"
  ${EndIf}
!macroend

; Some virus scanners keep the program file open for minutes, and Tauri's check would give up then.
; When our own process has ended, the file moves aside, which Windows allows, and the check finds nobody.
!macro FF_MOVE_ASIDE seconds
  IntOp $R4 ${seconds} * 4
  ${Do}
    nsis_tauri_utils::FindProcessCurrentUser "${MAINBINARYNAME}.exe"
    Pop $R5
    ${If} $R5 <> 0
      Delete "$INSTDIR\${MAINBINARYNAME}.old"
      ClearErrors
      Rename "$INSTDIR\${MAINBINARYNAME}.exe" "$INSTDIR\${MAINBINARYNAME}.old"
      ${IfNot} ${Errors}
        ${ExitDo}
      ${EndIf}
    ${EndIf}
    Sleep 250
    IntOp $R4 $R4 - 1
  ${LoopUntil} $R4 <= 0
  ClearErrors
!macroend

!macro NSIS_HOOK_PREINSTALL
  ${If} ${FileExists} "$INSTDIR\${MAINBINARYNAME}.exe"
    ${If} $UpdateMode = 1
      !insertmacro FF_MOVE_ASIDE 60
    ${Else}
      !insertmacro FF_MOVE_ASIDE 5
    ${EndIf}
    !insertmacro CheckIfAppIsRunning "$INSTDIR\${MAINBINARYNAME}.exe" "${PRODUCTNAME}"
  ${EndIf}
  ; Files that the new version does not have any more must not stay behind.
  ${If} ${FileExists} "$INSTDIR\backend\*.*"
    RMDir /r "\\?\$INSTDIR\backend.old"
    Rename "$INSTDIR\backend" "$INSTDIR\backend.old"
  ${EndIf}
!macroend

!macro NSIS_HOOK_POSTINSTALL
  RMDir /r "\\?\$INSTDIR\backend.old"
  Delete "$INSTDIR\${MAINBINARYNAME}.old"
!macroend

; A stopped installation gives the old files back.
Function .onInstFailed
  ${If} ${FileExists} "$INSTDIR\backend.old\*.*"
    RMDir /r "$INSTDIR\backend"
    Rename "$INSTDIR\backend.old" "$INSTDIR\backend"
  ${EndIf}
  ${If} ${FileExists} "$INSTDIR\${MAINBINARYNAME}.old"
    Delete "$INSTDIR\${MAINBINARYNAME}.exe"
    Rename "$INSTDIR\${MAINBINARYNAME}.old" "$INSTDIR\${MAINBINARYNAME}.exe"
  ${EndIf}
FunctionEnd

!macro NSIS_HOOK_PREUNINSTALL
  ${If} ${FileExists} "$INSTDIR\${MAINBINARYNAME}.exe"
    !insertmacro FF_MOVE_ASIDE 5
  ${EndIf}
  RMDir /r "\\?\$INSTDIR\backend.old"
  Delete "$INSTDIR\${MAINBINARYNAME}.old"
!macroend

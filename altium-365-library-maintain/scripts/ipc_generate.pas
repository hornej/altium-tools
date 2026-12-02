var
    SD, Lib, LibIt, FP, Grp, Primitive : IDispatch;
    Target, ReportPath, Name, Tab : String;
    Rows : TStringList;
Target := '__LIB__';
ReportPath := '__READBACK__';
if FileExists(Target) then begin ResultText := 'ERROR: staging library already exists'; Exit; end;
if Client.GetDocumentByPath(Target) <> Nil then begin ResultText := 'ERROR: staging library already open'; Exit; end;
SD := Client.OpenNewDocument('PCBLIB', '', ExtractFileName(Target), False);
if SD = Nil then begin ResultText := 'ERROR: could not create library'; Exit; end;
try
    SD.DoSafeChangeFileNameAndSave(Target, 'PCBLIB');
    Client.ShowDocument(SD);
    Lib := PCBServer.GetCurrentPCBLibrary;
    if Lib = Nil then begin ResultText := 'ERROR: library did not open'; Exit; end;
    if not SameText(Lib.Board.FileName, Target) then begin ResultText := 'ERROR: wrong library'; Exit; end;
    SandboxLog('IPC batch ready');
    ResetParameters;
    RunProcess('PCB:BatchPCBLibCreate');
    if not SD.DoFileSave('') then begin ResultText := 'ERROR: library save failed'; Exit; end;
    Client.CloseDocument(SD);
    SD := Client.OpenDocument('PCBLIB', Target);
    Lib := PCBServer.GetPCBLibraryByPath(Target);
    if Lib = Nil then begin ResultText := 'ERROR: saved library did not reopen'; Exit; end;
    Rows := TStringList.Create;
    Tab := #9;
    try
        LibIt := Lib.LibraryIterator_Create;
        try
            LibIt.SetState_FilterAll;
            FP := LibIt.FirstPCBObject;
            while FP <> Nil do begin
                Name := FP.Name;
                Rows.Add('footprint' + Tab + Name);
                Grp := FP.GroupIterator_Create;
                try
                    Grp.AddFilter_ObjectSet(AllObjects);
                    Primitive := Grp.FirstPCBObject;
                    while Primitive <> Nil do begin
                        if Primitive.ObjectId = ePadObject then
                            Rows.Add('pad' + Tab + Name + Tab + Primitive.Name + Tab +
                                IntToStr(Primitive.X - FP.X) + Tab + IntToStr(Primitive.Y - FP.Y) + Tab +
                                IntToStr(Primitive.TopXSize) + Tab + IntToStr(Primitive.TopYSize) + Tab +
                                FloatToStr(Primitive.Rotation) + Tab + Layer2String(Primitive.Layer) + Tab +
                                IntToStr(Primitive.TopShape))
                        else if Primitive.ObjectId = eTrackObject then
                            Rows.Add('track' + Tab + Name + Tab + Layer2String(Primitive.Layer) + Tab +
                                IntToStr(Primitive.X1 - FP.X) + Tab + IntToStr(Primitive.Y1 - FP.Y) + Tab +
                                IntToStr(Primitive.X2 - FP.X) + Tab + IntToStr(Primitive.Y2 - FP.Y));
                        Primitive := Grp.NextPCBObject;
                    end;
                finally FP.GroupIterator_Destroy(Grp); end;
                FP := LibIt.NextPCBObject;
            end;
        finally Lib.LibraryIterator_Destroy(LibIt); end;
        Rows.SaveToFile(ReportPath);
    finally Rows.Free; end;
    ResultText := 'saved and reopened staged library';
finally
    if SD <> Nil then if not SD.Modified then Client.CloseDocument(SD);
end;

from device_bridge.csv_loader import CsvFormatError, Frame, load_csv


def test_load_sd_format(tmp_path):
    path = tmp_path / "DATA_001.CSV"
    path.write_text(
        "Timestamp_ms,Seq,AccX,AccY,AccZ,GyroX,GyroY,GyroZ,CSI_Variance,State\n"
        "0,0,102,-245,2028,12,-8,5,0,1\n"
        "20,1,118,-230,2010,15,-10,6,0,1\n",
        encoding="utf-8",
    )
    frames = load_csv(str(path))
    assert frames[0] == Frame(0, 0, (102, -245, 2028), (12, -8, 5), 0, 1)


def test_load_g_unit_synthetic(tmp_path):
    path = tmp_path / "fall.csv"
    path.write_text(
        "Timestamp_ms,Seq,AccX_g,AccY_g,AccZ_g,GyroX,GyroY,GyroZ\n"
        "0,0,0.150,1.100,0.750,60.0,25.0,-18.0\n",
        encoding="utf-8",
    )
    frames = load_csv(str(path))
    assert frames[0].acc == (307, 2253, 1536)
    assert frames[0].gyro == (983, 410, -295)
    assert frames[0].state is None


def test_bad_rows_skipped(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text(
        "Timestamp_ms,Seq,AccX,AccY,AccZ,GyroX,GyroY,GyroZ\n"
        "0,0,102,-245,2028,12,-8,5\n"
        "junk,line\n"
        "20,1,118,-230,2010,15,-10,6\n",
        encoding="utf-8",
    )
    assert len(load_csv(str(path))) == 2


def test_non_monotonic_ts_clamped(tmp_path):
    path = tmp_path / "reorder.csv"
    path.write_text(
        "Timestamp_ms,Seq,AccX,AccY,AccZ,GyroX,GyroY,GyroZ\n"
        "40,2,102,-245,2028,12,-8,5\n"
        "20,1,118,-230,2010,15,-10,6\n",
        encoding="utf-8",
    )
    frames = load_csv(str(path))
    assert frames[1].ts_ms == 40


def test_empty_file_raises(tmp_path):
    path = tmp_path / "empty.csv"
    path.write_text("", encoding="utf-8")
    try:
        load_csv(str(path))
        raise AssertionError("expected CsvFormatError")
    except CsvFormatError:
        pass

from ksfdc_mstr_tbl_migration.cli import main


def test_main_returns_zero(capsys):
    assert main() == 0
    captured = capsys.readouterr()
    assert "KSFDC MSTR TBL MIGRATION is ready." in captured.out

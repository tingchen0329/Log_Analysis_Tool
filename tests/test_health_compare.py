"""
介面健康檢查比對測試（V25）：以 tests/fixtures/interfaces 產出「本季」報表，
再用 openpyxl 改出「上季」報表（只改數值，不需要另外的 Log），涵蓋每一種比對結果：
  持續增加 / 新出現 / 仍存在 / 未再增加 / 已改善 / 計數器重設 / 以 Serial Number 配對改名設備 / 新增 / 移除設備
"""
import importlib.util
import os
import shutil
import tempfile
import unittest

from openpyxl import load_workbook

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC = importlib.util.spec_from_file_location("cla", os.path.join(HERE, "..", "Cisco_Log_Analysis.py"))
cla = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(cla)
IFX = os.path.join(HERE, "fixtures", "interfaces")
FX = os.path.join(HERE, "fixtures")


def edit_report(src: str, dst: str, edits, drop_hosts=(), rename=None, drop_cols=()):
    """複製健康檢查報表並修改：edits = [(host, 介面, 欄名, 值)]；drop_hosts 移除設備；rename = (舊, 新)。"""
    wb = load_workbook(src)
    for sheet in ("摘要", "介面明細"):
        ws = wb[sheet]
        col = {c.value: c.column for c in ws[1]}
        for r in range(ws.max_row, 1, -1):
            if ws.cell(r, 1).value in drop_hosts:
                ws.delete_rows(r)
        if rename:
            for r in range(2, ws.max_row + 1):
                if ws.cell(r, 1).value == rename[0]:
                    ws.cell(r, 1).value = rename[1]
        if sheet == "介面明細":
            for host, iface, name, value in edits:
                row = next(r for r in range(2, ws.max_row + 1)
                           if ws.cell(r, 1).value == host and ws.cell(r, 2).value == iface)
                ws.cell(row, col[name]).value = value
        for name in drop_cols:                       # 模擬舊版報表（沒有這些欄位）
            if name in col:
                ws.delete_cols(col[name])
                col = {c.value: c.column for c in ws[1]}
    wb.save(dst)


class TestHealthCompare(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.new = os.path.join(cls.tmp, "本季.xlsx")
        cla.write_health_excel(cls.new, cla.analyze_health(IFX, log=lambda _m: None))
        cls.old = os.path.join(cls.tmp, "上季.xlsx")
        A = "ACC-STK-IF"
        edit_report(cls.new, cls.old, [
            (A, "Gi1/0/5", "CRC/FCS", 0), (A, "Gi1/0/5", "Input 封包", 40000000),      # CRC 0 → 20：持續增加
            (A, "Gi1/0/5", "判定", ""), (A, "Gi1/0/5", "問題 / 建議", ""),
            (A, "Te1/1/1", "Output drops", 1000000),                                   # drops 增加 2,900 萬
            (A, "Te1/1/1", "Output bytes", 10000000),
            (A, "Gi1/0/4", "狀態", "connected"), (A, "Gi1/0/4", "判定", ""),            # 本季才 err-disabled
            (A, "Gi1/0/4", "問題 / 建議", ""),
            (A, "Gi1/0/1", "雙工", "a-half"), (A, "Gi1/0/1", "判定", "警告"),          # 上季半雙工 → 已改善
            (A, "Gi1/0/1", "問題 / 建議", "半雙工連線（a-half） → 確認兩端設定"),
            (A, "Gi2/0/2", "Input 封包", 99999999999),                                 # 封包變少 → 重開機
            ("N9K-IF", "Eth1/2", "計數器清除", "1y2w"),                                 # 本季 never → 重開機
            ("C1300-IF", "Gi1/0/3", "Rx 光功率 (dBm)", -3.5),
        ], drop_hosts=("WLC-IF",), rename=("CX-ACC-IF", "CX-OLD-NAME"))
        cls.r = cla.compare_any(cls.old, cls.new)
        cls.res = cls.r.result
        cls.by = {(i.host, i.iface): i for i in cls.res.ifaces()}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_kind_and_names(self):
        self.assertEqual((cla.report_kind(self.new), self.r.kind), ("health", "health"))
        self.assertEqual(self.r.default_name(), "介面健康比對_上季_vs_本季.xlsx")

    def test_still_increasing(self):
        gi5 = self.by[("ACC-STK-IF", "Gi1/0/5")]
        self.assertEqual((gi5.category, gi5.delta["crc"], gi5.delta["in_pkts"]), ("持續增加", 20, 10000000))
        self.assertEqual(gi5.findings[0].title, "本期 CRC 20（0.00020%）")
        te = self.by[("ACC-STK-IF", "Te1/1/1")]                    # C9300：drops 以 bytes 計
        self.assertEqual((te.category, te.level), ("持續增加", cla.LV_WARN))

    def test_unchanged_errors_are_not_increasing(self):
        gi6 = self.by[("ACC-STK-IF", "Gi1/0/6")]                   # CRC 5,000 兩季相同
        self.assertEqual((gi6.category, gi6.delta["crc"]), ("未再增加", 0))

    def test_state_changes(self):
        self.assertEqual(self.by[("ACC-STK-IF", "Gi1/0/4")].category, "新出現")
        self.assertEqual(self.by[("ACC-STK-IF", "Gi1/0/2")].category, "仍存在")
        better = self.by[("ACC-STK-IF", "Gi1/0/1")]
        self.assertEqual((better.category, better.issue()), ("已改善", "上季：半雙工連線（a-half）"))

    def test_counter_reset(self):
        gi = self.by[("ACC-STK-IF", "Gi2/0/2")]
        self.assertIn("Input 封包 比上季少", gi.reset)
        self.assertEqual(gi.delta["in_pkts"], int(gi.cur["Input 封包"]))      # 重設後用本季累計值
        eth2 = self.by[("N9K-IF", "Eth1/2")]
        self.assertIn("never（重開機）", eth2.reset)
        self.assertEqual((eth2.category, eth2.delta["crc"]), ("持續增加", 92113))
        self.assertEqual(cla.parse_age("1y2w"), 31536000 + 2 * 604800)
        self.assertEqual(cla.parse_age("3d04h"), 3 * 86400 + 4 * 3600)
        self.assertEqual(cla.parse_age("00:01:02"), 62)
        self.assertEqual(cla.parse_age("2 day 11 hr 16 min 23 sec"), 2 * 86400 + 11 * 3600 + 16 * 60 + 23)
        self.assertEqual(cla.parse_age("never"), float("inf"))

    def test_device_matching(self):
        dev = {d.host: d for d in self.res.devices}
        self.assertEqual(dev["CX-ACC-IF"].match, "Serial Number（上季 Hostname：CX-OLD-NAME）")
        self.assertEqual(dev["WLC-IF"].match, "新增設備")
        counts = {n: c for n, c, _u in self.r.counts()}
        # 持續增加：Gi1/0/5、Te1/1/1，以及重開機後的 Eth1/2（重設後的累計值全算本期）
        self.assertEqual((counts["新增設備"], counts["移除設備"], counts["持續增加"]), (1, 0, 3))

    def test_excel(self):
        out = os.path.join(self.tmp, "cmp.xlsx")
        self.r.write(out)
        wb = load_workbook(out)
        self.assertEqual(wb.sheetnames, ["比對摘要", "持續增加", "狀態變化", "介面比對明細", "比對說明"])
        grow = wb["持續增加"]
        self.assertEqual(grow.max_row, 4)
        self.assertEqual(grow["B2"].value, "ACC-STK-IF")
        summary = wb["比對摘要"]
        head = [c.value for c in summary[1]]
        wlc = next(r for r in range(2, summary.max_row + 1) if summary.cell(r, 1).value == "WLC-IF")
        self.assertEqual(summary.cell(wlc, 1).fill.fgColor.rgb[-6:], cla.FILL_ADD)       # 新增設備整列淡綠
        detail = wb["介面比對明細"]
        dh = [c.value for c in detail[1]]
        row = next(r for r in detail.iter_rows(min_row=2, values_only=True) if r[0] == "C1300-IF" and r[1] == "Te1/0/2")
        self.assertEqual(row[dh.index("Rx 本季 (dBm)")], -16.99)
        self.assertIn("持續增加", head)

    def test_old_v24_report_without_new_columns(self):
        """舊版報表（沒有 Serial Number / Output 封包…）仍可比對：以 Hostname 配對，缺欄位的計數器不算增量。"""
        old = os.path.join(self.tmp, "舊版.xlsx")
        edit_report(self.new, old, [("ACC-STK-IF", "Gi1/0/5", "CRC/FCS", 0)],
                    drop_cols=("Serial Number", "Output 封包", "Output bytes", "Stomped CRC"))
        r = cla.compare_any(old, self.new).result
        gi5 = next(i for i in r.ifaces() if i.host == "ACC-STK-IF" and i.iface == "Gi1/0/5")
        self.assertEqual((gi5.category, "out_pkts" in gi5.delta), ("持續增加", False))
        self.assertTrue(all(d.match.startswith("Hostname") for d in r.devices))

    def test_mixed_or_wrong_reports(self):
        maint = os.path.join(self.tmp, "維護.xlsx")
        devices, aps, _ = cla.analyze_folder(FX, log=lambda _m: None)
        cla.write_excel(maint, devices, aps)
        with self.assertRaises(cla.CompareError) as e:
            cla.compare_any(maint, self.new)
        self.assertIn("種類不同", str(e.exception))
        out = os.path.join(self.tmp, "cmp2.xlsx")
        self.r.write(out)
        with self.assertRaises(cla.CompareError) as e:
            cla.compare_any(out, self.new)
        self.assertIn("比對報表", str(e.exception))
        self.assertEqual(cla.compare_any(maint, maint).kind, "maintenance")   # 維護報表照舊


if __name__ == "__main__":
    unittest.main()

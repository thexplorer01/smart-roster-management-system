"""Exercise the actual Streamlit script when its runtime is installed."""
from datetime import date
from pathlib import Path
import unittest

try:
    from streamlit.testing.v1 import AppTest
except ModuleNotFoundError as error:
    if error.name != "streamlit":
        raise
    AppTest = None


@unittest.skipIf(AppTest is None, "Install requirements.txt to run Streamlit smoke tests")
class AppSmokeTests(unittest.TestCase):
    def launch(self):
        path = Path(__file__).resolve().parents[1] / "app.py"
        self.app = AppTest.from_file(str(path), default_timeout=15).run()
        self.assertFalse(self.app.exception)

    def click(self, label):
        button = next(widget for widget in self.app.button if widget.label == label)
        button.click().run()
        self.assertFalse(self.app.exception)

    def radio(self, label, value):
        next(widget for widget in self.app.radio if widget.label == label).set_value(value).run()
        self.assertFalse(self.app.exception)

    def select(self, label, value):
        next(widget for widget in self.app.selectbox if widget.label == label).select(value).run()
        self.assertFalse(self.app.exception)

    def status(self, value, gaps):
        metrics = {metric.label: metric.value for metric in self.app.metric}
        self.assertEqual(metrics["Roster status"], value)
        self.assertEqual(metrics["Slots with gaps"], str(gaps))

    def test_december_demo_buttons_and_rerun_persistence(self):
        self.launch()
        self.click("Generate monthly draft")
        self.status("Valid draft", 0)
        self.radio("View", "Brand")
        self.select("Day filter", date(2026, 12, 6))
        tables = [table.value for table in self.app.dataframe]
        coverage = next(table for table in tables if "Required" in table)
        self.assertEqual(dict(zip(coverage["Process"], coverage["Required"])),
                         {"Customer Support": 1, "Abandoned Cart Conversions": 0})
        self.radio("Workspace", "December change demo")
        self.click("Mark Asha Naik unavailable")
        self.status("Invalid draft", 2)
        self.click("Apply suggested changes")
        self.status("Valid draft", 0)
        self.radio("Scenario", "Multi-resource")
        self.click("Mark Diya Sen unavailable")
        self.status("Invalid draft", 1)
        self.click("Apply suggested changes")
        self.click("Finalize roster")
        self.status("Finalized", 0)
        self.radio("Workspace", "Downloads")
        self.status("Finalized", 0)

    def test_manual_edit_blocks_finalization(self):
        self.launch()
        self.click("Generate monthly draft")
        self.radio("Workspace", "Edit & repair")
        self.select("Roster date", date(2026, 12, 10))
        self.app.multiselect[0].set_value([])
        self.click("Save assignment")
        self.status("Invalid draft", 1)
        finalize = next(widget for widget in self.app.button if widget.label == "Finalize roster")
        self.assertTrue(finalize.proto.disabled)


if __name__ == "__main__":
    unittest.main()

"""Run the production scripts in a simulated Roblox plot. Set LUAU to the CLI path."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PlotStudioTests(unittest.TestCase):
    def run_luau(self, *files, checks=""):
        paths = ["tests/plotstudio_mock.luau", files[0]]
        source = "\n".join((ROOT / name).read_text(encoding="utf-8") for name in paths)
        scenario = "\n".join((ROOT / name).read_text(encoding="utf-8") for name in files[1:])
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "studio.luau"
            # Keep production intact and visible through lexical scope. Test
            # locals need their own frame instead of consuming its 200 registers.
            script.write_text(source + "\n;(function()\n" + scenario + "\n" + checks + "\nend)()\n",
                              encoding="utf-8")
            result = subprocess.run([os.environ.get("LUAU", "luau"), str(script)],
                                    capture_output=True, timeout=30, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            return result.stdout

    def test_guest(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_guest.luau")
        self.assertIn("Plot Studio guest checks passed", log)

    def test_guest_continues_independent_repairs(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_continue437.luau")
        self.assertIn("Guest continuation checks passed", log)

    def test_main_build_ignores_vehicles(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_vehicles438.luau")
        self.assertIn("Vehicle exclusion checks passed", log)

    def test_owner_outdoor_moves(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_owneroutdoor443.luau")
        self.assertIn("Owner outdoor move checks passed", log)

    def test_owner_mixed_outdoor_landings(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_ownerlanding443.luau")
        self.assertIn("Owner landing checks passed", log)

    def test_guest_outdoor_retries(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_outdoor439.luau")
        self.assertIn("Guest outdoor retry checks passed", log)

    def test_guest_podiums(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_guest_podium431.luau")
        self.assertIn("Guest podium tests passed", log)

    def test_selected_upload(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_upload441.luau")
        self.assertIn("Plot Studio upload checks passed", log)

    def test_owner_move_stacks(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_movestacks442.luau")
        self.assertIn("Owner move stack checks passed", log)

    def test_guest_multi_stacks(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_multistack441.luau")
        self.assertIn("Guest multi-stack checks passed", log)

    def test_guest_two_stacks(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_guest432.luau")
        self.assertIn("Guest two-stack checks passed", log)

    def test_guest_grid_and_recovery(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_guest433.luau")
        self.assertIn("Guest grid and recovery checks passed", log)

    def test_guest_surplus_repair(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_guest434.luau")
        self.assertIn("Guest surplus repair checks passed", log)

    def test_guest_floor_height(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_guest435.luau")
        self.assertIn("Guest floor height checks passed", log)

    def test_guest_guide_purchase(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_guide440.luau")
        self.assertIn("Guest guide purchase checks passed", log)

    def test_guest_supported_podiums(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_support440.luau")
        self.assertIn("Guest supported podium checks passed", log)

    def test_guest_chairs(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_chairs436.luau")
        self.assertIn("Guest chair height checks passed", log)

    def test_guest_spot_guide(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_guestguide436.luau")
        self.assertIn("Guest spot guide checks passed", log)

    def test_guest_palm_heights(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_palms436.luau")
        self.assertIn("Guest palm height checks passed", log)

    def test_guest_elevator(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_elevator433.luau")
        self.assertIn("Guest elevator checks passed", log)

    def test_cylinder_geometry(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_cylinder432.luau")
        self.assertIn("Cylinder geometry checks passed", log)

    def test_save17_repairs(self):
        for case, expected in [
            ("modern", "Modern podium checks passed"),
            ("vertical", "Vertical outdoor checks passed"),
            ("cylinder", "Cylinder axis checks passed"),
            ("chairs", "Mixed chair checks passed"),
        ]:
            with self.subTest(case=case):
                log = self.run_luau("PlotStudio/PlotStudio.lua", f"tests/plotstudio_{case}428.luau")
                self.assertIn(expected, log)

    def test_spots(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_geometry.luau")
        self.assertIn("Plot Studio geometry checks passed", log)

    def test_repair(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_repair.luau")
        self.assertIn("Plot Studio repair checks passed", log)

    def test_storeys(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_storeys.luau")
        self.assertIn("Plot Studio storey checks passed", log)

    def test_storefront(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_storefront.luau")
        self.assertIn("Plot Studio storefront checks passed", log)

    def test_finishes(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_finishes.luau")
        self.assertIn("Plot Studio finish checks passed", log)

    def test_deck_capture(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_deck_capture.luau")
        self.assertIn("Plot Studio deck capture checks passed", log)

    def test_deck_support(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_deck_support.luau")
        self.assertIn("Plot Studio deck support checks passed", log)

    def test_deck_repair(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_deck_repair.luau")
        self.assertIn("Plot Studio deck repair checks passed", log)

    def test_five_levels(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_five_levels.luau")
        self.assertIn("Plot Studio five level checks passed", log)

    def test_floor_controls(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_floor_controls.luau")
        self.assertIn("Plot Studio floor controls checks passed", log)

    def test_actions44(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_actions44.luau")
        self.assertIn("Plot Studio actions checks passed", log)

    def test_delete44(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_delete44.luau")
        self.assertIn("Plot Studio deletion checks passed", log)

    def test_capture44(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_capture44.luau")
        self.assertIn("Plot Studio capture 4.4 checks passed", log)

    def test_build44(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_build44.luau")
        self.assertIn("Plot Studio build checks passed", log)

    def test_logged_ceilings(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_ceilings45.luau")
        self.assertIn("Plot Studio logged panels passed", log)

    def test_panel_safety(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_panel_safety45.luau")
        self.assertIn("Plot Studio panel safety passed", log)

    def test_panel_clearance(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_clearance46.luau")
        self.assertIn("Plot Studio clearance checks passed", log)
        self.assertIn("Plot Studio panel guards passed", log)

    def test_door45(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_door45.luau")
        self.assertIn("Plot Studio door checks passed", log)

    def test_staging47(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_staging47.luau")
        self.assertIn("Plot Studio staging checks passed", log)

    def test_door47(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_door47.luau")
        self.assertIn("Plot Studio legacy door checks passed", log)

    def test_grid47(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_grid47.luau")
        self.assertIn("Plot Studio grid checks passed", log)

    def test_large_preview(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_large48.luau")
        self.assertIn("Plot Studio large preview passed", log)

    def test_preview_recovery(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_preview49.luau")
        self.assertIn("Plot Studio preview recovery passed", log)

    def test_large_repair410(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_large_repair410.luau")
        self.assertIn("Large repair checks passed", log)

    def test_plot3_gable_and_outdoor(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_gable414.luau")
        self.assertIn("Gable and outdoor checks passed", log)

    def test_barrel411(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_barrel411.luau")
        self.assertIn("Barrel roof checks passed", log)

    def test_plot3_412(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_plot3_412.luau")
        self.assertIn("Plot3 4.12 replay passed", log)

    def test_podiums412(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_podiums412.luau")
        self.assertIn("Podium verification passed", log)

    def test_selling413(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_selling413.luau")
        self.assertIn("Selling frame checks passed", log)

    def test_stacking(self):
        # A fresh runtime isolates independent cases, while each case retains
        # unresolved orders across its own Stop, late arrival, and re-clicks.
        cases = (
            "success", "multi", "saved-owner", "generic", "sampled-finish", "mixed-finish", "delayed", "timeout-reclick",
            "wrong-position", "wrong-rotation", "wrong-type", "wrong-size",
            "wrong-offset", "wrong-color", "wrong-material", "wrong-selling-point",
            "ambiguous-arrivals", "moved-existing", "stop", "ownership",
            "ambiguous-seed", "off-plot", "other-owner-seed", "unsupported-seed",
        )
        for case in cases:
            with self.subTest(case=case):
                log = self.run_luau(
                    "PlotStudio/PlotStudio.lua", "tests/plotstudio_stacking.luau",
                    checks=f'runStackScenario("{case}")')
                self.assertIn("Plot Studio stacking checks passed: " + case, log)

    def test_plot3_413(self):
        log = self.run_luau("PlotStudio/PlotStudio.lua", "tests/plotstudio_plot3_413.luau")
        self.assertIn("Plot3 alignment replay passed", log)

    def test_diagnostic_snapshot(self):
        self.run_luau("PlotStudio/PlotStudio_Diagnostic.lua", checks="""
            mock.item("101",CFrame.new(12,1,0),"chair001")
            local report=buildReport()
            assert(report.ownTargetVerified and report.targetPlotName=="Plot1")
            assert(report.targetPlot.objects[1].attributes.GUID=="chair001")
            assert(report.targetPlot.objects[1].cframe.components[1]==12)
            assert(watched.BeginMoveItem and watched.CancelMoveItem and watched.MoveItem)
            local sample=serializeArgs("3",nil,0,{__BuildSession="private",other=true})
            assert(sample.values[4].value.__BuildSession==nil and sample.values[4].value.other)
            mock.plot:SetAttribute("OwnerUserId",99)
            assert(not buildReport().ownTargetVerified)
        """)


if __name__ == "__main__":
    unittest.main()

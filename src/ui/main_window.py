
from pathlib import Path
import sys
from pathlib import Path

# Add the src directory to Python's import path
SRC_DIR = Path(__file__).resolve().parents[1]

if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import h5py
from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtGui import QPalette, QColor
from PySide6.QtGui import QDoubleValidator
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QScrollArea,QHBoxLayout,QVBoxLayout,QPushButton,QLabel,QStackedWidget,QFrame,QFileDialog,QLineEdit,QTableWidget,QTableWidgetItem,QHeaderView,QMessageBox,QComboBox,QGroupBox,QFormLayout,QAbstractItemView,QRadioButton,QButtonGroup,QCheckBox,QDoubleSpinBox,QFormLayout,QSpinBox,QPlainTextEdit,QRadioButton,QButtonGroup,QDialog,QDialogButtonBox,QGridLayout,QSizePolicy)
from PySide6.QtGui import QIcon
def resource_path(relative_path):
    if getattr(sys, "frozen", False):
        base_path = Path(sys._MEIPASS)
    else:
        base_path = Path(__file__).resolve().parents[2]

    return base_path / relative_path

"""Fluent Journal Generator Backend."""

from pathlib import Path
import math

class NoWheelComboBox(QComboBox):

    def wheelEvent(self, event):

        # Ignore mouse wheel when dropdown is closed
        if not self.view().isVisible():
            event.ignore()
            return

        super().wheelEvent(event)

class JournalGenerator:

    def __init__(self, config):
        self.config = config

        self.mesh_path = config.get("mesh_path")
        self.solver_settings = config.get("solver", {})
        self.viscous_models = config.get("viscous_models", {})
        self.materials = config.get("materials", {})
        self.boundary_conditions = config.get("boundary_conditions", {})
        self.operating_conditions = config.get("operating_conditions", {})
        self.methods = config.get("methods", {})
        self.controls = config.get("controls", {})
        self.reports = config.get("reports", {})

        self.study = config.get("study", {})
        self.points = self.study.get("points", [])
        self.run_controls = self.study.get("run_controls", {})

        self.output = config.get("output", {})

        self.lines = []
        self.warnings = []

    
    # GENERAL FUNCTIONS
    

    def add(self, text):
        self.lines.append(str(text))

    def comment(self, text):
        self.add(f"; {text}")

    @staticmethod
    def quote(value):
        value = str(value).replace("\\", "\\\\").replace('"', '\\"')
        return f'"{value}"'

    
    # DIRECTION COMPONENTS
    

    @staticmethod
    def calculate_direction(alpha, beta):
        alpha = math.radians(float(alpha))
        beta = math.radians(float(beta))

        return {
            "x": -math.cos(alpha) * math.cos(beta),
            "y": -math.sin(beta),
            "z": -math.sin(alpha) * math.cos(beta),
        }

    
    # SOLVER SETTINGS
    

    def set_solver(self):
        settings = self.solver_settings

        time = settings.get("time", "Steady")
        solver = settings.get("solver", "Pressure-Based")
        model = settings.get("viscous_model", "k-omega SST")

        if time == "Steady":
            self.add("/define/models/steady yes")
        elif "First" in time:
            self.add("/define/models/unsteady-1st-order yes")
        else:
            self.add("/define/models/unsteady-2nd-order yes")

        if solver == "Pressure-Based":
            self.add("/define/models/solver/pressure-based yes")

            energy_enabled = settings.get("energy", False)
            self.add(
                f"/define/models/energy "
                f"{'yes no no no yes' if energy_enabled else 'no'}"
            )

        else:
            self.add("/define/models/solver/density-based-implicit yes")

            # Energy is always enabled for Density-Based solver
            self.add("/define/models/energy yes")

        
        model_command = self.viscous_models.get(
            model,
            "kw-sst" if model == "k-omega SST" else None
        )

        if model_command:
            self.add(f"/define/models/viscous/{model_command} yes")
        else:
            self.warnings.append(f"Unknown viscous model: {model}")

        if settings.get("external_aero_favorable_conditions"):
            self.add(
                "/solve/initialize/set-hyb-initialization "
                "general-settings 10 1 1 relative yes yes no"
            )

    
    # STEADY PRESSURE-BASED METHODS AND CONTROLS


    def set_steady_pressure_based_methods_controls(self):
        """Write steady pressure-based solution methods and controls."""
        if self.solver_settings.get("solver", "Pressure-Based") != "Pressure-Based":
            return
        if self.solver_settings.get("time", "Steady") != "Steady":
            return

        methods = self.methods or {}
        controls = self.controls or {}
        model = str(self.solver_settings.get("viscous_model", "k-omega SST")).lower()
        is_sa = "spalart" in model or model.strip() in {"sa", "s-a"}
        is_kepsilon = "epsilon" in model or "k-e" in model

        self.comment("STEADY PRESSURE-BASED SOLUTION METHODS")

        # Pseudo-time method: 0=Off, 1=Global Time Step
        pseudo = controls.get("pseudo_time_method", "Off")
        pseudo_value = 1 if pseudo == "Global Time Step" else 0
        self.add("/solve/set/pseudo-time-method")
        self.add("formulation")
        self.add(str(pseudo_value))
        

        urf_command = ("/solve/set/pseudo-time-method/relaxation-factors"if pseudo_value == 1 else "/solve/set/under-relaxation")

        # Flux type
        self.add("/solve/set flux-type")
        self.add("yes" if methods.get("auto_select", False) else "no")
        if not methods.get("auto_select", False):
            flux = methods.get("flux_type", "Rhie-Chow: distance based")
            self.add("1" if "momentum" in str(flux).lower() else "0")

        # P-V coupling
        coupling_map = {"SIMPLE": 20, "SIMPLEC": 21, "PISO": 22, "Coupled": 24}
        coupling = methods.get("scheme", "SIMPLE")
        self.add("/solve/set/p-v-coupling")
        self.add(str(coupling_map.get(coupling, 20)))

        # Gradient scheme
        gradient = methods.get("gradient", "Least Squares Cell Based")
        node_based = "node" in str(gradient).lower()
        least_squares = "least" in str(gradient).lower()
        self.add("/solve/set/gradient-scheme")
        self.add("yes" if node_based else "no")
        self.add("yes" if least_squares else "no")

        # Discretization numerical IDs
        pressure_map = {
            "Standard": 10, "Linear": 11, "Second Order": 12,
            "Body Force Weighted": 13, "PRESTO!": 14,
        }
        spatial_map = {
            "First Order Upwind": 0, "First Order": 0,
            "Second Order Upwind": 1, "QUICK": 4,
            "Third Order MUSCL": 6,
        }

        self.add("/solve/set/discretization-scheme")
        self.add("pressure")
        self.add(str(pressure_map.get(methods.get("pressure", "Second Order"), 12)))
        self.add("q")

        self.add("/solve/set/discretization-scheme")
        self.add("mom")
        self.add(str(spatial_map.get(methods.get("momentum", "Second Order Upwind"), 1)))
        self.add("q")
        

        # Turbulence discretization depends on the selected model.
        if is_sa:
            # Modified Turbulent Viscosity
            self.add(f"{urf_command} nut")
            self.add(str(controls.get(
                "Modified Turbulent Viscosity", 0.8
            )))

            # Turbulent Viscosity
            self.add(f"{urf_command} turb-viscosity")
            self.add(str(controls.get(
                "Turbulent Viscosity", 0.8
            )))
            
        elif is_kepsilon:
            self.add("/solve/set/discretization-scheme")
            self.add("k")
            self.add(str(spatial_map.get(methods.get("turbulent_kinetic_energy", "Second Order Upwind"), 1)))
            self.add("q")
            

            self.add("/solve/set/discretization-scheme")
            self.add("epsilon")
            self.add(str(spatial_map.get(methods.get("turbulent_dissipation_rate", "Second Order Upwind"), 1)))
            self.add("q")
            
        else:
            self.add("/solve/set/discretization-scheme")
            self.add("k")
            self.add(str(spatial_map.get(methods.get("turbulent_kinetic_energy", "Second Order Upwind"), 1)))
            self.add("q")
            

            self.add("/solve/set/discretization-scheme")
            self.add("omega")
            self.add(str(spatial_map.get(methods.get("specific_dissipation_rate", "Second Order Upwind"), 1)))
            self.add("q")
            

        if self.solver_settings.get("energy", False):
            self.add("/solve/set/discretization-scheme")
            self.add("temperature")
            self.add(str(spatial_map.get(methods.get("energy", "Second Order Upwind"), 1)))
            self.add("q")
            

        # Under-relaxation factors
        self.comment("SOLUTION CONTROLS: UNDER-RELAXATION")

        common_urf = [
            ("Density", "density", 1.0),
            ("Body Forces", "body-force", 1.0),
        ]

        for gui_name, tui_name, default in common_urf:
            if gui_name in controls:
                self.add(f"{urf_command} {tui_name}")
                self.add(str(controls.get(gui_name, default)))

        if is_sa:
            self.add(f"{urf_command} nut")
            self.add(str(controls.get("Modified Turbulent Viscosity", 0.8)))

        elif is_kepsilon:
            self.add(f"{urf_command} k")
            self.add(str(controls.get("Turbulent Kinetic Energy", 0.8)))

            self.add(f"{urf_command} epsilon")
            self.add(str(controls.get("Turbulent Dissipation Rate", 0.8)))

        else:
            self.add(f"{urf_command} k")
            self.add(str(controls.get("Turbulent Kinetic Energy", 0.8)))

            self.add(f"{urf_command} omega")
            self.add(str(controls.get("Specific Dissipation Rate", 0.8)))

        if self.solver_settings.get("energy", False):
            self.add(f"{urf_command} temperature")
            self.add(str(controls.get("Energy", 0.75)))


        # P-V CONTROLS
        self.comment("P-V CONTROLS")
        self.add("/solve/set p-v-controls")

        if pseudo_value == 0:
            self.add(str(controls.get("flow_courant", 200)))

        # These values are controlled by the GUI and written ONLY here
        self.add(str(controls.get("explicit_momentum_urf", 0.5)))
        self.add(str(controls.get("explicit_pressure_urf", 0.5)))
        self.lines.extend(["q"] * 10)


    # MATERIAL SETTINGS
    

    def set_materials(self):
        material = self.materials

        if not material:
            return

        name = material.get("material", "air")
        density_model = material.get("density_model", "constant")
        viscosity_model = material.get("viscosity_model", "sutherland")

        self.comment("MATERIAL SETTINGS")
        self.add(f"/define/materials/change-create/{name}")
        self.add(name)
        self.add("yes")
        self.add(density_model)

        if density_model == "constant":
            self.add(str(material.get("density", 1.225)))
            self.add("no")
            self.add("no")
            self.add("no")
            self.add("no")
            self.add("no")
            self.add("no")
            return

        self.add("no")
        self.add("no")
        self.add("yes")
        self.add(viscosity_model)

        if viscosity_model == "constant":
            self.add(str(material.get("viscosity", 1.7894e-5)))

        elif viscosity_model == "sutherland":
            self.add("three-coefficient-method")
            self.add(str(material.get(
                "sutherland_reference_viscosity", 1.7894e-5
            )))
            self.add(str(material.get(
                "sutherland_reference_temperature", 273.11
            )))
            self.add(str(material.get("sutherland_constant", 110.56)))

        elif viscosity_model == "power-law":
            self.add("three-coefficient-method")
            self.add(str(material.get(
                "power_reference_viscosity", 1.7894e-5
            )))

        self.add("no")
        self.add("no")
        self.add("no")

    
    # REPORT DEFINITIONS
 

 
    def set_reports(self, report_directory=None):
        reports = self.reports
        compute_from = reports.get("compute_from")
        definitions = reports.get("definitions", {})
        zones = reports.get("zones", [])

        self.comment("REFERENCE VALUES")

        bc_type = self.boundary_conditions.get(compute_from, {}).get("type")

        if bc_type == "Velocity Inlet":
            self.add("/report/reference-values/compute")
            self.add("velocity-inlet")
            self.add(compute_from)
        elif bc_type == "Pressure Far-Field":
            self.add("/report/reference-values/compute")
            self.add("pressure-far-field")
            self.add(compute_from)
        else:
            self.warnings.append(f"Invalid compute-from boundary: {compute_from}")
            return

        self.add("q")
        self.comment("REPORT DEFINITIONS")

        # Create the report definitions once.
        for name, enabled in definitions.items():
            if not enabled:
                continue

            report_type = "force" if name in ("Fx", "Fy", "Fz") else "moment"

            self.add("/solve/report-definitions/add")
            self.add(name)
            self.add(report_type)
            self.add("thread-names")

            for zone in zones:
                self.add(zone)

            self.add("()")

            if name == "Fx":
                self.add("force-vector 1 0 0")
            elif name == "Fy":
                self.add("force-vector 0 1 0")
            elif name == "Fz":
                self.add("force-vector 0 0 1")
            elif name == "Mx":
                self.add("mom-axis 1 0 0")
                self.add("scaled? no")
            elif name == "My":
                self.add("mom-axis 0 1 0")
                self.add("scaled? no")
            elif name == "Mz":
                self.add("mom-axis 0 0 1")
                self.add("scaled? no")

            self.add("q")

        # Create custom report definitions once.
        for custom_report in reports.get("custom_reports", []):
            report_name = custom_report.get("name", "").strip()
            report_type = custom_report.get("type")
            boundaries = custom_report.get("boundaries", [])

            if not report_name or not boundaries:
                self.warnings.append(
                    f"Skipping invalid custom report: {report_name or '(unnamed)'}"
                )
                continue

            if report_type == "Mass Flow Rate":
                self.add("/solve/report-definitions/add")
                self.add(report_name)
                self.add("flux-massflow")
                self.add("zone-names")

                for boundary in boundaries:
                    self.add(boundary)

                self.add("()")
                self.add("q")
                self.add("q")
                self.add("q")

            elif report_type == "Area-Weighted Average":
                self.add("/solve/report-definitions/add")
                self.add(report_name)
                self.add("surface-areaavg")
                self.add("field")
                self.add("total-pressure")
                self.add("surface-names")

                for boundary in boundaries:
                    self.add(boundary)

                self.add("()")
                self.add("q")
                self.add("q")
                self.add("q")

            else:
                self.warnings.append(
                    f"Unsupported custom report type for {report_name}: {report_type}"
                )


    def add_report_files(self, directory, label):
        """Create report files inside the current operating-point directory."""
        definitions = self.reports.get("definitions", {})
        custom_reports = self.reports.get("custom_reports", [])

        # Force and moment reports
        for name, enabled in definitions.items():
            if not enabled:
                continue

            report_path = Path(directory) / f"{name}.out"

            report_file_name = f"{name}"

            self.add(
                f"/solve/report-files/add {report_file_name} "
                f"report-defs {name} () "
                f"file-name {self.quote(report_path.as_posix())} q"
            )

        # Custom reports
        for custom_report in custom_reports:
            report_name = custom_report.get("name", "").strip()
            boundaries = custom_report.get("boundaries", [])

            if not report_name or not boundaries:
                continue

            report_path = Path(directory) / f"{report_name}.out"

            report_file_name = f"{report_name}"

            self.add(
                f"/solve/report-files/add {report_file_name} "
                f"report-defs {report_name} () "
                f"file-name {self.quote(report_path.as_posix())} q"
            )


    def set_convergence_criteria(self):
        """Set the user-defined continuity residual convergence target."""
        criterion = self.output.get("continuity_convergence_criterion", 1e-5)
        criterion = float(criterion)
        if not 0.0 < criterion <= 1.0:
            raise ValueError(
                "The continuity convergence criterion must be greater than 0 and no greater than 1."
            )

        self.comment("CONTINUITY RESIDUAL CONVERGENCE CRITERION")
        self.add("/solve/monitors/residual/convergence-criteria")

        self.add(f"{criterion:.12g}")
        self.lines.extend([""] * 10)

    
    # OPERATING POINTS
    

    def get_points(self):
        unique = []
        seen = set()

        for point in self.points:
            alpha = float(point["alpha"])
            beta = float(point["beta"])
            key = (round(alpha, 8), round(beta, 8))

            if key in seen:
                continue

            seen.add(key)
            direction = self.calculate_direction(alpha, beta)

            unique.append({
                "alpha": alpha,
                "beta": beta,
                "x": direction["x"],
                "y": direction["y"],
                "z": direction["z"],
            })

        return unique


    def set_operating_boundary(self, point):
        direction = self.calculate_direction(
            point["alpha"], point["beta"]
        )

        updated_zones = 0

        for zone_name, bc in self.boundary_conditions.items():
            bc_type = bc.get("type")

            if bc_type == "Pressure Far-Field":
                updated_zones += 1
                self.add("/define/boundary-conditions/pressure-far-field")
                self.add(zone_name)
                self.add("no")
                self.add(str(bc.get("gauge_pressure", 0.0)))
                self.add("no")
                self.add(str(bc.get("mach", 2.6)))
                self.add("no")
                self.add(str(bc.get("temperature", 288.15)))
                self.add("yes")
                self.add("no")
                self.add(str(direction["x"]))
                self.add("no")
                self.add(str(direction["y"]))
                self.add("no")
                self.add(str(direction["z"]))
                self.add("no")
                self.add("yes")
                self.add("0.1")
                self.add("0.01")

            elif bc_type == "Mass-Flow outlet":
                updated_zones += 1
                self.add("/define/boundary-conditions/mass-flow-outlet")
                self.add(zone_name)
                self.add("yes")
                self.add("yes")
                self.add("no")
                self.add(str(bc.get("mass_flow_rate", 1.0)))

            elif bc_type == "Pressure Outlet":
                updated_zones += 1

                self.add("/define/boundary-conditions/pressure-outlet")
                self.add(zone_name)
                self.add("yes")
                self.add("no")
                self.add(str(bc.get("gauge_pressure", 0.0)))
                self.add("no")
                self.add(str(bc.get("temperature", 288.15)))
                self.add("no")
                self.add("yes")
                self.add("no")
                self.add("yes")
                self.add("0.1")
                self.add("0.01")
                self.add("yes")
                self.add("no")
                self.add("no")
                self.add("no")

            elif bc_type == "Velocity Inlet":
                updated_zones += 1
                density_model = str(
                    self.materials.get("density_model", "constant")
                ).strip().lower().replace("_", "-").replace(" ", "-")

                self.add("/define/boundary-conditions/velocity-inlet")
                self.add(zone_name)
                self.add("yes")
                self.add("yes")
                self.add("no")

                if density_model == "constant":
                    self.add(str(bc.get("velocity", 100.0)))
                    self.add("no")
                    self.add(str(bc.get("gauge_pressure", 0.0)))
                    self.add("yes")

                elif density_model == "ideal-gas":
                    mach = float(bc.get("mach", 1.0))
                    temperature = float(bc.get("temperature", 288.15))
                    gamma = 1.4
                    gas_constant = 287.05
                    equivalent_velocity = round(
                        mach * math.sqrt(gamma * gas_constant * temperature), 3
                    )
                    self.add(f"{equivalent_velocity:.3f}")
                    self.add("no")
                    self.add(str(bc.get("gauge_pressure", 0.0)))
                    self.add("yes")

                self.add("no")
                self.add(str(direction["x"]))
                self.add("no")
                self.add(str(direction["y"]))
                self.add("no")
                self.add(str(direction["z"]))
                self.add("no")

                if density_model == "ideal-gas":
                    self.add(str(bc.get("temperature", 288.15)))
                    self.add("no")

                self.add("yes")
                self.add("5")
                self.add("1")
                # Velocity inlet settings have been written above.

        if updated_zones == 0:
            self.warnings.append(
                "No Pressure Far-Field boundary was found to update."
            )

    @staticmethod
    def format_angle_folder(axis, value):
        """Return stable angle-based folder names such as b_0 and a_1.0."""
        value = float(value)
        if abs(value) < 1e-10:
            value = 0.0
        prefix = "a" if axis == "alpha" else "b"
        return f"{prefix}_{value:g}"

    def get_parent_axis(self):
        """Beta is the parent axis except for a beta sweep, where alpha is fixed."""
        configured_axis = self.study.get("folder_parent_axis")
        if configured_axis in ("alpha", "beta"):
            return configured_axis

        design = self.study.get("design", "")
        if design == "Sweep β (fixed α)":
            return "alpha"
        if (
            design == "Sweep + custom α–β combinations"
            and self.study.get("include_beta_sweep", False)
        ):
            return "alpha"
        return "beta"

    def get_case_name(self, index, point=None):
        """Use the child angle folder name as the case-file basename."""
        if point is None:
            return f"case_{index}"

        parent_axis = self.get_parent_axis()
        child_axis = "beta" if parent_axis == "alpha" else "alpha"
        return self.format_angle_folder(child_axis, point[child_axis])

    
    # OUTPUT DIRECTORY
    

    def get_output_root(self):
        root = self.output.get("root_directory", "").strip()
        folder = self.output.get("folder_name", "").strip()
        return Path(root) / folder

    def get_case_directory(self, label, point=None):
        """Build <parent-angle>/<child-angle> directories for each operating point."""
        base = self.get_output_root()
        if point is None:
            return base / label

        parent_axis = self.get_parent_axis()
        child_axis = "beta" if parent_axis == "alpha" else "alpha"
        parent_folder = self.format_angle_folder(parent_axis, point[parent_axis])
        child_folder = self.format_angle_folder(child_axis, point[child_axis])
        return base / parent_folder / child_folder

    
    # SAVE OUTPUT FILES
    

    def save_case_files(self, directory, label, file_types, cas_directory=None):
        """
        CAS is stored separately from the solution exports. The caller supplies
        the parent folder for the automatic first case or the parent-angle
        folder for later cases. DAT and EnSight files stay in the case folder.
        """
        cas_directory = Path(cas_directory) if cas_directory else directory.parent

        for file_type in file_types:

            if file_type == "cas":
                path = cas_directory / f"{label}.cas.h5"
                self.add("/file/write-case")
                self.add(self.quote(path.as_posix()))

            elif file_type == "dat":
                path = directory / f"{label}.dat.h5"
                self.add("/file/write-data")
                self.add(self.quote(path.as_posix()))

            elif file_type == "encas":
                path = directory / f"{label}.encas"
                self.add("/file/export/ensight-gold")
                self.add(f"{label}")
                self.add("x-coordinate")
                self.add("y-coordinate")
                self.add("z-coordinate")
                self.add("mach-number")
                self.add("total-pressure")
                self.add("pressure")
                self.add("pressure-coefficient")
                self.add("absolute-pressure")
                self.add("temperature")
                self.add("total-temperature")
                self.add("y-plus")
                self.add("x-wall-shear")
                self.add("y-wall-shear")
                self.add("z-wall-shear")
                self.add("viscosity-ratio")
                self.add("q-criterion")
                self.add(",")
                self.add("yes")
                self.add("*")
                self.add(",")
                self.add(",")
                self.add("yes")
            else:
                self.warnings.append(
                    f"Unsupported output file type: {file_type}"
                )

    
    # RUN ONE OPERATING POINT
    

    def run_point(
        self, point, label, file_types, *,
        define_reports=False, cas_directory=None
    ):
        alpha = float(point["alpha"])
        beta = float(point["beta"])

        self.comment("")
        self.comment(f"CASE {label}: Alpha={alpha:g}, Beta={beta:g}")
        self.comment("")

        # Apply the operating-point boundary conditions first.
        self.set_operating_boundary(point)

        directory = self.get_case_directory(label, point)
        report_directory = directory.parent

        # Create the parent-angle folder before defining reports.
        mkdir_command = f"mkdir -p {self.quote(report_directory.as_posix())}"
        self.add(f"/system {self.quote(mkdir_command)}")

        # Compute From and report definitions must follow the first case's
        # boundary-condition commands. Define them exactly once.
        if define_reports:
            self.set_reports(report_directory)

        # Create and enter the operating-point directory.
        mkdir_command = f"mkdir -p {self.quote(directory.as_posix())}"
        self.add(f"/system {self.quote(mkdir_command)}")
        self.add(f"/chdir {self.quote(directory.as_posix())}")
        self.add_report_files(directory, label)

        # Initialize the solution.
        self.add("/solve/initialize/hyb-initialization")

        # Run steady iterations.
        if self.run_controls.get("time_formulation", "Steady") == "Steady":
            iterations = int(self.run_controls.get("iterations", 500))
            self.add("/solve/iterate")
            self.add(str(iterations))
        else:
            self.warnings.append(
                "Transient run controls are not implemented yet."
            )

        # CAS is saved separately; data and EnSight exports stay in directory.
        self.save_case_files(
            directory, label, file_types, cas_directory=cas_directory
        )


    # GENERATE JOURNAL
    

    def generate(self):
        self.lines = []
        self.warnings = []

        if not self.mesh_path:
            raise ValueError("mesh_path is required.")

        points = self.get_points()

        # Read mesh.
        self.add(
            f"/file/read-case "
            f"{self.quote(Path(self.mesh_path).as_posix())}"
        )

        # Configure the simulation.
        self.set_solver()
        self.set_materials()
        # Set operating pressure from GUI
        operating_pressure = float(self.operating_conditions.get("operating_pressure", 101325.0))
        self.add(f"/define/operating-conditions/operating-pressure "f"{operating_pressure:.3f}")
        self.add("q")
        self.add("q")

        create_base_case = bool(self.output.get("create_base_case_files", False))
        if create_base_case and not points:
            raise ValueError(
                "A first operating point is required to create the optional base-case files."
            )


        base_point = points[0] if create_base_case else None
        study_points = points[1:] if create_base_case else points


        # Report reference values are deferred until run_point() has applied
        # the first operating point's boundary conditions.
        self.set_convergence_criteria()

        # Apply steady pressure-based methods and controls before initializing
        # and running the first operating point.
        self.set_steady_pressure_based_methods_controls()
        warped_face_correction = self.controls.get("warped_face_gradient_correction",False)
        self.add("/solve/set/warped-face-gradient-correction")
        self.add(f"enable {'yes' if warped_face_correction else 'no'}")
        self.add("q")
        self.add("q")
        self.add("q")

        reports_defined = False

        if create_base_case:
            base_label = self.get_case_name(1, base_point)
            self.run_point(
                base_point,
                base_label,
                self.output.get("base_case_file_types", []),
                define_reports=True,
                # First-case CAS is beside the b_0/a_0 folder tree.
                cas_directory=self.get_output_root(),
            )
            reports_defined = True

        first_remaining_index = 2 if create_base_case else 1
        for index, point in enumerate(study_points, first_remaining_index):
            label = self.get_case_name(index, point)
            case_directory = self.get_case_directory(label, point)
            self.run_point(
                point,
                label,
                self.output.get("study_case_file_types", []),
                define_reports=not reports_defined,
                # Later CAS goes in the parent-angle folder; DAT/EnSight
                # exports remain in the child operating-point folder.
                cas_directory=case_directory.parent,
            )
            reports_defined = True

        if not points:
            self.warnings.append("No operating points provided.")

        


        return "\n".join(self.lines) + "\n"


class OutputSetupDialog(QDialog):
    """Configure output-file naming and location;"""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Output File Setup")
        self.resize(900, 480)
        self.setMinimumWidth(760)
        self.setObjectName("OutputSetupDialog")

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 24, 26, 22)
        root.setSpacing(18)

        heading = QLabel("Output file setup")
        heading.setObjectName("OutputHeading")
        root.addWidget(heading)
        subtitle = QLabel(
            "Choose your working directory and journal naming."
        )
        subtitle.setObjectName("OutputSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        identity = QGroupBox("Directory options")
        identity.setObjectName("OutputGroup")
        grid = QGridLayout(identity)
        grid.setContentsMargins(18, 22, 18, 18)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(12)

        self.ta_id = QSpinBox()
        self.ta_id.setRange(0, 999999999)
        self.ta_id.setValue(1)
        self.folder_name = QLineEdit()
        self.folder_name.setPlaceholderText("e.g. intake_sweep")
        self.journal_name = QLineEdit()
        self.journal_name.setText("run_study.jou")

        grid.addWidget(QLabel("TA ID"), 0, 0)
        grid.addWidget(self.ta_id, 1, 0)
        grid.addWidget(QLabel("Folder name"), 0, 1)
        grid.addWidget(self.folder_name, 1, 1)
        grid.addWidget(QLabel("Journal file name"), 0, 2)
        grid.addWidget(self.journal_name, 1, 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 2)
        grid.setColumnStretch(2, 2)

        grid.addWidget(QLabel("Root directory"), 2, 0)
        self.root_directory = QLineEdit("/depo/users/home/1//")
        self.root_directory.setPlaceholderText("Select or enter a root directory")
        self.browse_root_button = QPushButton("Browse…")
        root_row = QHBoxLayout()
        root_row.setSpacing(8)
        root_row.addWidget(self.root_directory, 1)
        root_row.addWidget(self.browse_root_button)
        grid.addLayout(root_row, 2, 1, 1, 2)
        root.addWidget(identity)

        note = QLabel()
        note.setObjectName("OutputNote")
        note.setWordWrap(True)
        root.addWidget(note)
        root.addStretch(1)

        actions = QHBoxLayout()
        actions.addStretch(1)
        self.cancel_button = QPushButton("Cancel")
        self.generate_button = QPushButton("Generate")
        self.generate_button.setObjectName("PrimaryAction")
        actions.addWidget(self.cancel_button)
        actions.addWidget(self.generate_button)
        root.addLayout(actions)

        self.browse_root_button.clicked.connect(self.choose_root_directory)
        self.cancel_button.clicked.connect(self.reject)
        self.generate_button.clicked.connect(self.handle_generate)
        self.ta_id.valueChanged.connect(self.update_default_root)

    def update_default_root(self, value):
        self.root_directory.setText(f"/depo/users/home/{value}//")

    def choose_root_directory(self):
        selected = QFileDialog.getExistingDirectory(
            self, "Select root directory", self.root_directory.text()
        )
        if selected:
            self.root_directory.setText(selected)

    def get_output_settings(self):
        return {
            "create_base_case_files": True,
            "base_case_file_types": ["cas", "dat", "encas"],
            "ta_id": self.ta_id.value(),
            "folder_name": self.folder_name.text().strip(),
            "journal_file_name": self.journal_name.text().strip(),
            "root_directory": self.root_directory.text().strip(),
        }

    def handle_generate(self):
        settings = self.get_output_settings()
        if not settings["folder_name"]:
            QMessageBox.warning(self, "Folder name required", "Enter a folder name.")
            return
        if not settings["journal_file_name"]:
            QMessageBox.warning(self, "Journal name required", "Enter a journal file name.")
            return
        if "/" in settings["folder_name"] or "\\\\" in settings["folder_name"]:
            QMessageBox.warning(self, "Invalid folder name", "Use a folder name, not a path.")
            return
        if "/" in settings["journal_file_name"] or "\\\\" in settings["journal_file_name"]:
            QMessageBox.warning(self, "Invalid journal name", "Enter a file name, not a path.")
            return
        self.accept()


class AddCustomReportDialog(QDialog):
    def __init__(self, boundary_zones, existing_report=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Edit Report" if existing_report else "Add New Report")
        self.setMinimumWidth(500)
        self.report_data = None
        existing_report = existing_report or {}

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        layout.addWidget(QLabel("Report Name"))
        self.name_edit = QLineEdit(existing_report.get("name", ""))
        self.name_edit.setPlaceholderText("Enter report name")
        layout.addWidget(self.name_edit)

        layout.addWidget(QLabel("Report Type"))
        self.type_combo = QComboBox()
        self.type_combo.addItems(["Mass Flow Rate", "Area-Weighted Average"])
        old_type = existing_report.get("type")
        if old_type:
            self.type_combo.setCurrentText(old_type)
        layout.addWidget(self.type_combo)

        if self.type_combo.currentText() == "Area-Weighted Average":
            self.variable_label = QLabel("Variable: Total Pressure")
        else:
            self.variable_label = QLabel("Variable: Mass Flow Rate")
        self.type_combo.currentTextChanged.connect(self._update_variable_label)
        layout.addWidget(self.variable_label)

        layout.addWidget(QLabel("Select Boundaries"))
        self.boundary_checkboxes = {}
        boundary_widget = QWidget()
        boundary_layout = QVBoxLayout(boundary_widget)
        boundary_layout.setContentsMargins(0, 0, 0, 0)
        for _, zone_name in boundary_zones:
            cb = QCheckBox(zone_name)
            cb.setChecked(zone_name in existing_report.get("boundaries", []))
            self.boundary_checkboxes[zone_name] = cb
            boundary_layout.addWidget(cb)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(boundary_widget)
        scroll.setMinimumHeight(180)
        layout.addWidget(scroll)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel_btn = QPushButton("Cancel")
        save_btn = QPushButton("Save Report" if existing_report else "Create Report")
        save_btn.setObjectName("PrimaryAction")
        buttons.addWidget(cancel_btn)
        buttons.addWidget(save_btn)
        layout.addLayout(buttons)
        cancel_btn.clicked.connect(self.reject)
        save_btn.clicked.connect(self._save)

    def _update_variable_label(self, report_type):
        self.variable_label.setText(
            "Variable: Total Pressure" if report_type == "Area-Weighted Average"
            else "Variable: Mass Flow Rate"
        )

    def _save(self):
        name = self.name_edit.text().strip()
        if not name:
            QMessageBox.warning(self, "Report Name Required", "Enter a report name.")
            return
        if any(ch in name for ch in '\\/:*?"<>|') or any(ord(ch) < 32 for ch in name):
            QMessageBox.warning(self, "Invalid Report Name", "Use a name without path or reserved filename characters.")
            return
        boundaries = [n for n, cb in self.boundary_checkboxes.items() if cb.isChecked()]
        if not boundaries:
            QMessageBox.warning(self, "Boundary Selection Required", "Select at least one boundary.")
            return
        self.report_data = {
            "name": name,
            "type": self.type_combo.currentText(),
            "boundaries": boundaries,
        }
        self.accept()


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()


        # -----------------------------------
        # Window settings
        # -----------------------------------
        self.project_dir = (
            Path(sys._MEIPASS)
            if getattr(sys, "frozen", False)
            else Path(__file__).resolve().parents[2]
        )

        self.setWindowTitle("Fluent Preprocessor")

        self.setWindowIcon(
            QIcon(str(resource_path("image/app.ico")))
        )

        self.resize(1360, 860)
        self.setMinimumSize(1100, 720)

        # Initialize mesh and boundary data FIRST
        self.mesh_file_path = None
        self.boundary_zones = []
        self.boundary_conditions = {}

        # -----------------------------------
        # Logo path
        # -----------------------------------
        self.logo_path = resource_path("image/images.png")

        # -----------------------------------
        # Mesh settings
        # -----------------------------------
        self.mesh_file_path = None

        # -----------------------------------
        # Navigation settings
        # -----------------------------------
        self.pages = {}
        self.nav_buttons = {}

        self.navigation_items = [
            "Mesh",
            "Solver Settings",
            "Materials",
            "Boundary Conditions",
            "Report Definitions",
            "Parametric Study",
            "Control and Methods",
            "Output Files",
            "Preview Journal",
            "SLURM Job Script",
            
        ]

        # -----------------------------------
        # Build application
        # -----------------------------------
        self.create_ui()
        self.apply_styles()

        # Open Mesh initially
        self.show_page("Mesh")

    def update_energy_for_solver(self, *args):
        if self.solver_options["Density-Based"].isChecked():
            self.energy_checkbox.setChecked(True)
    ##
    # START JOURNAL FILE
    ##

    def start_journal_file(self):

        mesh_path = self.mesh_file_path.as_posix()

        self.journal_commands = [f'/file/read-mesh "{mesh_path}"']

    def generate_solver_commands(self):

        commands = []

        # ===
        # TIME FORMULATION
        # ===

        selected_time = next(
            name for name, button in self.time_options.items()
            if button.isChecked()
        )

        time_commands = {
            "Steady": "/define/models/steady yes",
            "Unsteady - First Order":
                "/define/models/unsteady-1st-order yes",
            "Unsteady - Second Order":
                "/define/models/unsteady-2nd-order yes",
        }

        commands.append(time_commands[selected_time])

        # ===
        # SOLVER TYPE
        # ===

        selected_solver = next(
            name for name, button in self.solver_options.items()
            if button.isChecked()
        )

        solver_commands = {
            "Pressure-Based":
                "/define/models/solver/pressure-based yes",
            "Density-Based":
                "/define/models/solver/density-based yes",
        }

        commands.append(solver_commands[selected_solver])

        # ENERGY EQUATION
        energy_enabled = (
            True if selected_solver == "Density-Based"
            else self.energy_checkbox.isChecked()
        )

        if selected_solver == "Density-Based":
            commands.append("/define/models/energy yes")
        else:
            commands.append(
                f"/define/models/energy {'yes no no no yes' if energy_enabled else 'no'}"
            )


        # VISCOUS MODEL
     
        selected_viscous = self.viscous_model.currentText()

        viscous_command = self.viscous_models[selected_viscous]

        commands.append(
            f"/define/models/viscous/{viscous_command} yes")

        # ===
        # STORE SELECTIONS
        # ===

        self.selected_solver_settings = {
            "time": selected_time,
            "solver": selected_solver,
            "energy": energy_enabled,
            "viscous_model": selected_viscous,}

        return commands
    

    def get_material_settings(self):

        density_model = self.density_models[
            self.density_model.currentText()
        ]

        viscosity_model = self.viscosity_models[
            self.viscosity_model.currentText()
        ]

        settings = {
            "material": "air",
            "density_model": density_model,
            "viscosity_model": viscosity_model,
            "specific_heat": self.specific_heat.value(),
            "thermal_conductivity": self.thermal_conductivity.value(),
        }

        # Only constant density has a user input
        if density_model == "constant":
            settings["density"] = self.density_value.value()

        # Only constant viscosity has a user input
        if viscosity_model == "constant":
            settings["viscosity"] = self.viscosity_value.value()
        elif viscosity_model == "sutherland":
            settings["sutherland_reference_viscosity"] = self.sutherland_ref_viscosity.value()
            settings["sutherland_reference_temperature"] = 273.11
            settings["sutherland_constant"] = 110.56
        elif viscosity_model == "power-law":
            settings["power_reference_viscosity"] = self.power_ref_viscosity.value()
            

        self.selected_material_settings = settings

        return settings


    
    ##
    # CREATE MAIN UI
    ##
    def create_ui(self):

        # Central widget
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        # Main horizontal layout
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        #=======
        # SIDEBAR
        #=======
        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(220)

        sidebar_layout = QVBoxLayout(self.sidebar)
        sidebar_layout.setContentsMargins(12, 20, 12, 20)
        sidebar_layout.setSpacing(8)

        # -----------------------------------
        # Sidebar logo
        # -----------------------------------
        sidebar_logo = QLabel()
        sidebar_logo.setObjectName("SidebarLogo")
        sidebar_logo.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        sidebar_logo.setFixedHeight(130)

        pixmap = QPixmap(str(self.logo_path))

        if not pixmap.isNull():
            scaled_pixmap = pixmap.scaled(
                170,
                120,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            sidebar_logo.setPixmap(scaled_pixmap)
        else:
            sidebar_logo.setText("Logo not found")
            print(f"Logo not found: {self.logo_path}")

        sidebar_layout.addWidget(sidebar_logo)
        sidebar_layout.addSpacing(15)

        # -----------------------------------
        # Navigation buttons
        # -----------------------------------
        for name in self.navigation_items:

            button = QPushButton(name)
            button.setObjectName("NavButton")
            button.setCursor(
                Qt.CursorShape.PointingHandCursor
            )
            button.setMinimumHeight(45)

            # Navigate to selected page
            button.clicked.connect(
                lambda checked=False, n=name: self.show_page(n)
            )

            sidebar_layout.addWidget(button)
            self.nav_buttons[name] = button

        # Push navigation buttons upwards
        sidebar_layout.addStretch()

        # -----------------------------------
        # Sidebar footer
        # -----------------------------------
        footer = QLabel(
            "Version 1.0\n"
            "Developed by\n"
            "Loads and Performance Team"
        )

        footer.setObjectName("SidebarFooter")
        footer.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        sidebar_layout.addWidget(footer)

        #=======
        # RIGHT SIDE
        #=======
        self.right_panel = QWidget()

        right_layout = QVBoxLayout(self.right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        # -----------------------------------
        # TOP BAR
        # -----------------------------------
        self.topbar = QFrame()
        self.topbar.setObjectName("TopBar")
        self.topbar.setFixedHeight(75)

        topbar_layout = QHBoxLayout(self.topbar)
        topbar_layout.setContentsMargins(25, 8, 25, 8)
        topbar_layout.setSpacing(15)

        # Top bar logo
        top_logo = QLabel()
        top_logo.setObjectName("TopLogo")
        top_logo.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )
        top_logo.setFixedSize(48, 48)

        top_pixmap = QPixmap(str(self.logo_path))

        if not top_pixmap.isNull():
            top_logo.setPixmap(
                top_pixmap.scaled(
                    46,
                    46,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        else:
            top_logo.setText("F")

        # Keep top logo hidden from layout as in your current UI
        # Uncomment if you want the top logo visible:
        # topbar_layout.addWidget(top_logo)

        # Application title
        app_title = QLabel("FLUENT PREPROCESSOR")
        app_title.setObjectName("AppTitle")
        app_title.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        topbar_layout.addWidget(app_title)

        right_layout.addWidget(self.topbar)

        # -----------------------------------
        # PAGE STACK
        # -----------------------------------
        self.page_stack = QStackedWidget()
        self.page_stack.setObjectName("PageStack")

        # Create application pages
        for name in self.navigation_items:

            if name == "Mesh":
                page = self.create_mesh_page()
            elif name == "Solver Settings":
                page = self.create_solver_settings_page()
            elif name == "Materials":
                page = self.create_materials_page()
            elif name == "Boundary Conditions":
                page = self.create_boundary_conditions_page()
            elif name == "Output Files":
                page = self.create_page(name)
            elif name == "Preview Journal":
                page = self.create_page(name)
            elif name == "Control and Methods":
                page = self.create_page(name)
            elif name == "SLURM Job Script":
                page = self.create_slurm_page()
            else:
                page = self.create_page(name)
            self.pages[name] = page
            self.page_stack.addWidget(page)

        right_layout.addWidget(self.page_stack)

        #=======
        # ADD SIDEBAR AND RIGHT PANEL
        #=======
        main_layout.addWidget(self.sidebar)

        main_layout.addWidget(
            self.right_panel,
            stretch=1,
        )

    def create_slurm_page(self):

        page = QWidget()
        page.setObjectName("ContentPage")

        layout = QVBoxLayout(page)
        layout.setContentsMargins(35, 25, 35, 25)
        layout.setSpacing(14)

        # =========================
        # HEADING
        # =========================

        heading = QLabel("SLURM Job Script")
        heading.setObjectName("PageHeading")
        layout.addWidget(heading)

        divider = QFrame()
        divider.setObjectName("PageDivider")
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setFixedHeight(1)
        layout.addWidget(divider)

        description = QLabel(
            "Configure the SLURM job submission script for Fluent HPC runs."
        )
        description.setObjectName("PageDescription")
        description.setWordWrap(True)
        layout.addWidget(description)

        # =========================
        # JOB CONFIGURATION
        # =========================

        job_group = QGroupBox("JOB CONFIGURATION")
        job_group.setObjectName("SettingsCard")

        job_form = QFormLayout(job_group)
        job_form.setContentsMargins(18, 18, 18, 18)
        job_form.setSpacing(12)

        # Nodes
        self.slurm_nodes = QSpinBox()
        self.slurm_nodes.setRange(1, 999)
        self.slurm_nodes.setValue(8)

        job_form.addRow("Number of nodes:", self.slurm_nodes)

        # =========================
        # TIME LIMIT
        # =========================

        time_widget = QWidget()
        time_layout = QHBoxLayout(time_widget)
        time_layout.setContentsMargins(0, 0, 0, 0)
        time_layout.setSpacing(8)

        self.slurm_hours = QSpinBox()
        self.slurm_hours.setRange(0, 9999)
        self.slurm_hours.setValue(96)
        

        self.slurm_minutes = QSpinBox()
        self.slurm_minutes.setRange(0, 59)
        self.slurm_minutes.setValue(0)
        

        self.slurm_seconds = QSpinBox()
        self.slurm_seconds.setRange(0, 59)
        self.slurm_seconds.setValue(0)
        

        time_layout.addWidget(self.slurm_hours)
        time_layout.addWidget(self.slurm_minutes)
        time_layout.addWidget(self.slurm_seconds)

        job_form.addRow("Time limit:", time_widget)

        # =========================
        # PARTITION
        # =========================

        self.slurm_partition = QComboBox()
        self.slurm_partition.addItems(
            ["long", "short", "debug"]
        )

        job_form.addRow(
            "Partition:",
            self.slurm_partition
        )

        # =========================
        # EMAIL
        # =========================

        email_widget = QWidget()
        email_layout = QHBoxLayout(email_widget)
        email_layout.setContentsMargins(0, 0, 0, 0)
        email_layout.setSpacing(5)

        self.slurm_email_username = QLineEdit()
        self.slurm_email_username.setText("email")

        email_suffix = QLabel("")
        email_suffix.setObjectName("PageDescription")

        email_layout.addWidget(self.slurm_email_username)
        email_layout.addWidget(email_suffix)

        job_form.addRow(
            "Notification email:",
            email_widget
        )

        layout.addWidget(job_group)

        # =========================
        # FLUENT CONFIGURATION
        # =========================

        fluent_group = QGroupBox("FLUENT CONFIGURATION")
        fluent_group.setObjectName("SettingsCard")

        fluent_form = QFormLayout(fluent_group)
        fluent_form.setContentsMargins(18, 18, 18, 18)
        fluent_form.setSpacing(12)

        # =========================
        # EDITING TOGGLE BUTTON
        # =========================

        self.slurm_fluent_edit_button = QPushButton("Enable Editing")
        self.slurm_fluent_edit_button.setCheckable(True)
        self.slurm_fluent_edit_button.setChecked(False)

        fluent_form.addRow(self.slurm_fluent_edit_button)

        # Fluent executable
        self.slurm_fluent_path = QLineEdit()
        self.slurm_fluent_path.setText("/depo/mgmt/progs/ansys/v222/fluent/bin/fluent")
        self.slurm_fluent_path.setReadOnly(True)

        fluent_form.addRow("Fluent executable:",self.slurm_fluent_path)

      
        self.slurm_fluent_mode = QLineEdit("3ddp")
        self.slurm_fluent_mode.setReadOnly(True)

        fluent_form.addRow("Fluent mode:",self.slurm_fluent_mode)

        # MPI
        self.slurm_mpi = QLineEdit("hpcx")
        self.slurm_mpi.setReadOnly(True)

        fluent_form.addRow("MPI:",self.slurm_mpi)

        # Journal file - linked to Output Files
        self.slurm_journal = QLineEdit(self.output_journal_name.text().strip())
        self.slurm_journal.setReadOnly(True)

        fluent_form.addRow("Journal file:",self.slurm_journal)

        # Keep SLURM journal name synchronized with Output Files
        self.output_journal_name.textChanged.connect(self.slurm_journal.setText)

        # =========================
        # EDITING LOGIC
        # =========================

        def toggle_fluent_editing(checked):
            self.slurm_fluent_path.setReadOnly(not checked)
            self.slurm_fluent_mode.setReadOnly(not checked)
            self.slurm_mpi.setReadOnly(not checked)

            self.slurm_fluent_edit_button.setText("Lock Configuration" if checked else "Enable Editing")

        self.slurm_fluent_edit_button.toggled.connect(toggle_fluent_editing)
        layout.addWidget(fluent_group)

        # =========================
        # SAVE BUTTON
        # =========================

        save_button = QPushButton("Save SLURM File")
        save_button.setObjectName("PrimaryAction")
        save_button.setMinimumHeight(45)

        save_button.clicked.connect(
            self.save_slurm_file
        )

        layout.addWidget(save_button)

        layout.addStretch()

        return page
 
    # CREATE MESH PAGE
    def create_mesh_page(self):

        page = QWidget()
        page.setObjectName("ContentPage")

        layout = QVBoxLayout(page)
        layout.setContentsMargins(35, 30, 35, 30)
        layout.setSpacing(15)

        # Page heading
        heading = QLabel("Mesh")
        heading.setObjectName("PageHeading")
        layout.addWidget(heading)

        # Divider
        divider = QFrame()
        divider.setObjectName("PageDivider")
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setFixedHeight(1)
        layout.addWidget(divider)

        # Description
        description = QLabel(
            "Select and read your Fluent mesh file."
        )
        description.setObjectName("PageDescription")
        layout.addWidget(description)

        # Mesh label
        mesh_label = QLabel("Mesh File")
        mesh_label.setObjectName("MeshLabel")
        layout.addWidget(mesh_label)

        # Selected file path
        self.mesh_path_input = QLineEdit()
        self.mesh_path_input.setObjectName("MeshPathInput")
        self.mesh_path_input.setPlaceholderText(
            "No mesh file selected"
        )
        self.mesh_path_input.setReadOnly(True)
        layout.addWidget(self.mesh_path_input)

        # Buttons
        button_layout = QHBoxLayout()
        button_layout.setSpacing(12)

        # Browse button
        self.browse_mesh_button = QPushButton("Browse Mesh")
        self.browse_mesh_button.setObjectName(
            "BrowseMeshButton"
        )
        self.browse_mesh_button.setMinimumHeight(42)
        self.browse_mesh_button.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.browse_mesh_button.clicked.connect(
            self.browse_mesh_file
        )

        button_layout.addWidget(self.browse_mesh_button)

        # Read mesh button
        self.read_mesh_button = QPushButton("Read Mesh")
        self.read_mesh_button.setObjectName(
            "ReadMeshButton"
        )
        self.read_mesh_button.setMinimumHeight(42)
        self.read_mesh_button.setCursor(
            Qt.CursorShape.PointingHandCursor
        )
        self.read_mesh_button.clicked.connect(
            self.read_mesh_file
        )

        button_layout.addWidget(self.read_mesh_button)

        button_layout.addStretch()

        layout.addLayout(button_layout)

        # Status label
        self.mesh_status_label = QLabel(
            "Status: No mesh selected"
        )
        self.mesh_status_label.setObjectName("MeshStatus")
        layout.addWidget(self.mesh_status_label)

        # Boundary zones heading
        zones_heading = QLabel("Boundary Face Zones")
        zones_heading.setObjectName("MeshLabel")
        layout.addWidget(zones_heading)

        # Zone table
        self.zone_table = QTableWidget()
        self.zone_table.setObjectName("ZoneTable")

        self.zone_table.setColumnCount(2)
        self.zone_table.setHorizontalHeaderLabels(
            ["Zone ID", "Zone Name"]
        )

        self.zone_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers
        )

        self.zone_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )

        self.zone_table.setSelectionMode(
            QTableWidget.SelectionMode.SingleSelection
        )

        self.zone_table.verticalHeader().setVisible(False)

        header = self.zone_table.horizontalHeader()
        header.setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        header.setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )

        self.zone_table.setAlternatingRowColors(True)

        layout.addWidget(self.zone_table, stretch=1)

        return page

    def create_solver_settings_page(self):

        page = QWidget()
        page.setObjectName("ContentPage")

        layout = QVBoxLayout(page)
        layout.setContentsMargins(25, 15, 25, 15)
        layout.setSpacing(8)

        # ===
        # HEADING
        # ===

        heading = QLabel("Solver Settings")
        heading.setObjectName("PageHeading")
        layout.addWidget(heading)

        divider = QFrame()
        divider.setObjectName("PageDivider")
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setFixedHeight(1)
        layout.addWidget(divider)

        description = QLabel(
            "Configure your solver formulation and physical models."
        )
        description.setObjectName("PageDescription")
        layout.addWidget(description)

        # ===
        # TIME FORMULATION
        # ===

        time_group = QGroupBox("TIME FORMULATION")
        time_group.setObjectName("SettingsCard")

        time_layout = QHBoxLayout(time_group)
        time_layout.setContentsMargins(12, 18, 12, 8)
        time_layout.setSpacing(12)

        self.time_button_group = QButtonGroup(self)
        self.time_button_group.setExclusive(True)

        self.time_options = {}

        time_choices = [
            ("Steady", "Steady"),
            ("Unsteady\nFirst Order", "Unsteady - First Order"),
            ("Unsteady\nSecond Order", "Unsteady - Second Order"),
        ]

        for display_text, value in time_choices:

            button = QPushButton(display_text)
            button.setObjectName("OptionCard")
            button.setCheckable(True)
            button.setMinimumHeight(72)
            button.setCursor(Qt.CursorShape.PointingHandCursor)

            self.time_button_group.addButton(button)
            self.time_options[value] = button

            time_layout.addWidget(button, 1)

        self.time_options["Steady"].setChecked(True)

        layout.addWidget(time_group)

        # ===
        # SOLVER TYPE
        # ===

        solver_group = QGroupBox("SOLVER TYPE")
        solver_group.setObjectName("SettingsCard")

        solver_layout = QHBoxLayout(solver_group)
        solver_layout.setContentsMargins(12, 18, 12, 10)
        solver_layout.setSpacing(12)

        self.solver_button_group = QButtonGroup(self)
        self.solver_button_group.setExclusive(True)

        self.solver_options = {}

        solver_choices = [
            ("Pressure-Based", "Pressure-Based"),
            ("Density-Based", "Density-Based"),
        ]

        for display_text, value in solver_choices:

            button = QPushButton(display_text)
            button.setObjectName("OptionCard")
            button.setCheckable(True)
            button.setMinimumHeight(65)
            button.setCursor(Qt.CursorShape.PointingHandCursor)

            self.solver_button_group.addButton(button)
            self.solver_options[value] = button

            solver_layout.addWidget(button, 1)

        self.solver_options["Pressure-Based"].setChecked(True)

        layout.addWidget(solver_group)

        # ===
        # PHYSICAL MODELS
        # ===

        models_group = QGroupBox("PHYSICAL MODELS")
        models_group.setObjectName("SettingsCard")

        models_layout = QVBoxLayout(models_group)
        models_layout.setContentsMargins(18, 25, 18, 18)
        models_layout.setSpacing(16)

        # Energy equation option
        energy_container = QFrame()
        energy_container.setObjectName("EnergyContainer")

        energy_layout = QHBoxLayout(energy_container)
        energy_layout.setContentsMargins(14, 12, 14, 12)

        energy_text_layout = QVBoxLayout()
        energy_text_layout.setSpacing(4)

        energy_title = QLabel("Energy Equation")
        energy_title.setObjectName("SettingTitle")

        energy_description = QLabel(
            "Enable or disable the energy equation."
        )
        energy_description.setObjectName("SettingDescription")

        energy_text_layout.addWidget(energy_title)
        energy_text_layout.addWidget(energy_description)

        energy_layout.addLayout(energy_text_layout)
        energy_layout.addStretch()

        self.energy_checkbox = QCheckBox("Enabled")
        self.energy_checkbox.setObjectName("EnergyCheckBox")
        self.energy_checkbox.setChecked(False)

        self.energy_checkbox.toggled.connect(
            lambda checked: self.energy_checkbox.setText(
                "Enabled" if checked else "Disabled"
            )
        )

        energy_layout.addWidget(self.energy_checkbox)

        models_layout.addWidget(energy_container)
        self.solver_button_group.buttonToggled.connect(self.update_energy_for_solver)


        # Viscous model
        viscous_container = QFrame()
        viscous_container.setObjectName("ViscousContainer")

        viscous_layout = QVBoxLayout(viscous_container)
        viscous_layout.setContentsMargins(14, 12, 14, 12)
        viscous_layout.setSpacing(8)

        viscous_title = QLabel("Viscous Model")
        viscous_title.setObjectName("SettingTitle")

        viscous_description = QLabel(
            "Select the turbulence or flow model."
        )
        viscous_description.setObjectName("SettingDescription")

        self.viscous_model = QComboBox()
        self.viscous_model.setObjectName("SolverComboBox")
        self.viscous_model.setMinimumHeight(44)
        

        # Keep your existing model mapping
        self.viscous_models = {
            "k-omega SST": "kw-sst",
            "Spalart-Allmaras": "spalart-allmaras",
            #"Detached Eddy Simulation": "detached-eddy-simulation",
            #"Inviscid": "inviscid",
            #"k-kl-w": "k-kl-w",
            "k-epsilon Realizable": "ke-realizable",
            "k-epsilon RNG": "ke-rng",
            "k-epsilon Standard": "ke-standard",
            "k-omega BSL": "kw-bsl",
            "k-omega GEKO": "kw-geko",
            "k-omega Standard": "kw-standard",
            #"Laminar": "laminar",
            #"Large Eddy Simulation": "large-eddy-simulation",
            #"Mixing Length": "mixing-length",
            #"Reynolds Stress Model": "reynolds-stress-model",
            #"SAS": "sas",
            #"Transition SST": "transition-sst",
        }

        self.viscous_model.addItems(
            self.viscous_models.keys()
        )

        viscous_layout.addWidget(viscous_title)
        viscous_layout.addWidget(viscous_description)
        viscous_layout.addWidget(self.viscous_model)

        models_layout.addWidget(viscous_container)

        layout.addWidget(models_group)

        additional_group = QGroupBox("")
        additional_group.setObjectName("SettingsCard")
        additional_layout = QVBoxLayout(additional_group)

        self.external_aero_checkbox = QCheckBox(
            "Use External Aero Favorable Conditions"
        )
        self.external_aero_checkbox.setChecked(False)
        self.external_aero_checkbox.setToolTip(
            "This selection is transferred to the journal configuration. "
            "The matching Fluent TUI command still needs release-specific verification."
        )
        additional_layout.addWidget(self.external_aero_checkbox)

        layout.addWidget(additional_group)
        layout.addStretch()

        return page



    def create_materials_page(self):

        page = QWidget()
        page.setObjectName("ContentPage")

        layout = QVBoxLayout(page)
        layout.setContentsMargins(25, 18, 25, 18)
        layout.setSpacing(12)

        # ===
        # HEADING
        # ===

        heading = QLabel("Materials")
        heading.setObjectName("PageHeading")
        layout.addWidget(heading)

        description = QLabel(
            "Configure the fluid material properties for air."
        )
        description.setObjectName("PageDescription")
        layout.addWidget(description)

        # ===
        # FLUID MATERIAL
        # ===

        material_group = QGroupBox("FLUID MATERIAL")
        material_group.setObjectName("SettingsCard")

        material_layout = QVBoxLayout(material_group)
        material_layout.setContentsMargins(14, 18, 14, 12)
        material_layout.setSpacing(10)

        material_name = QLabel("Air")
        material_name.setObjectName("MaterialName")
        material_layout.addWidget(material_name)

        # ===
        # DENSITY
        # ===

        density_group = QGroupBox("Density")
        density_group.setObjectName("MaterialSubGroup")

        density_layout = QVBoxLayout(density_group)
        density_layout.setContentsMargins(12, 12, 12, 12)
        density_layout.setSpacing(8)

        self.density_model = QComboBox()
        self.density_model.setObjectName("SolverComboBox")

        self.density_models = {
            "Constant": "constant",
            "Ideal Gas": "ideal-gas",
            "Incompressible Ideal Gas": "incompressible-ideal-gas",
        }

        self.density_model.addItems(
            self.density_models.keys()
        )

        density_form = QFormLayout()
        density_form.addRow(
            "Density Model:",
            self.density_model
        )

        density_layout.addLayout(density_form)

        # Constant density input
        self.density_value = QDoubleSpinBox()
        self.density_value.setObjectName("MaterialInput")
        self.density_value.setRange(0.000001, 1e9)
        self.density_value.setDecimals(6)
        self.density_value.setValue(1.225)
        self.density_value.setSingleStep(0.1)
        

        self.density_value_row = QWidget()
        density_value_layout = QFormLayout(
            self.density_value_row
        )
        density_value_layout.setContentsMargins(0, 0, 0, 0)

        density_value_layout.addRow(
            "Density (kg/m³):",
            self.density_value
        )

        density_layout.addWidget(self.density_value_row)

        # Ideal gas information
        self.ideal_gas_info = QFrame()
        self.ideal_gas_info.setObjectName("InfoContainer")

        info_layout = QHBoxLayout(self.ideal_gas_info)
        info_layout.setContentsMargins(10, 8, 10, 8)

        info_icon = QLabel("i")
        info_icon.setObjectName("InfoIcon")
        info_icon.setFixedSize(22, 22)
        info_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.ideal_gas_message = QLabel(
            "Ideal Gas selected. Pressure Far-Field can only be "
            "used with the ideal gas density law. Energy equation must be enabled for ideal gas simulations."
        )
        self.ideal_gas_message.setObjectName("InfoMessage")
        self.ideal_gas_message.setWordWrap(True)

        info_layout.addWidget(info_icon)
        info_layout.addWidget(self.ideal_gas_message, 1)

        density_layout.addWidget(self.ideal_gas_info)

        material_layout.addWidget(density_group)

        # ===
        # VISCOSITY
        # ===

        viscosity_group = QGroupBox("Viscosity")
        viscosity_group.setObjectName("MaterialSubGroup")

        viscosity_layout = QVBoxLayout(viscosity_group)
        viscosity_layout.setContentsMargins(12, 12, 12, 12)
        viscosity_layout.setSpacing(8)

        self.viscosity_model = QComboBox()
        self.viscosity_model.setObjectName("SolverComboBox")

        self.viscosity_models = {
            "Constant": "constant",
            "Sutherland": "sutherland",
            "Power Law": "power-law",
        }

        self.viscosity_model.addItems(
            self.viscosity_models.keys()
        )

        viscosity_form = QFormLayout()
        viscosity_form.addRow(
            "Viscosity Model:",
            self.viscosity_model
        )

        viscosity_layout.addLayout(viscosity_form)

        # Dynamic viscosity settings
        self.viscosity_options_widget = QWidget()
        self.viscosity_options_layout = QVBoxLayout(
            self.viscosity_options_widget
        )
        self.viscosity_options_layout.setContentsMargins(
            0, 0, 0, 0
        )

        viscosity_layout.addWidget(
            self.viscosity_options_widget
        )

        material_layout.addWidget(viscosity_group)

        # ===
        # OTHER MATERIAL PROPERTIES
        # ===

        other_group = QGroupBox("Other Properties")
        other_group.setObjectName("MaterialSubGroup")

        other_form = QFormLayout(other_group)
        other_form.setContentsMargins(12, 12, 12, 12)
        other_form.setSpacing(8)

        self.specific_heat = QDoubleSpinBox()
        self.specific_heat.setObjectName("MaterialInput")
        self.specific_heat.setRange(0.001, 1e9)
        self.specific_heat.setDecimals(4)
        self.specific_heat.setValue(1006.43)
        

        self.thermal_conductivity = QDoubleSpinBox()
        self.thermal_conductivity.setObjectName("MaterialInput")
        self.thermal_conductivity.setRange(0.000001, 1e9)
        self.thermal_conductivity.setDecimals(6)
        self.thermal_conductivity.setValue(0.0242)
        

        other_form.addRow(
            "Specific Heat (J/(kg·K)):",
            self.specific_heat
        )

        other_form.addRow(
            "Thermal Conductivity (W/(m·K)):",
            self.thermal_conductivity
        )

        material_layout.addWidget(other_group)

        layout.addWidget(material_group)
        layout.addStretch()

        # ===
        # SIGNALS
        # ===

        self.density_model.currentTextChanged.connect(
            self.update_density_options
        )

        self.viscosity_model.currentTextChanged.connect(
            self.update_viscosity_options
        )

        # Initialize visibility and controls
        self.update_density_options()
        self.update_viscosity_options()

        return page

    
    def update_equivalent_speed(self, *args):
        """Update the displayed speed of sound multiplied by inlet Mach number."""
        if not hasattr(self, "bc_equivalent_speed_input"):
            return
        if not hasattr(self, "bc_mach_input") or not hasattr(self, "bc_temperature_input"):
            return

        gamma = 1.4
        gas_constant = 287.05
        temperature = self.bc_temperature_input.value()
        mach = self.bc_mach_input.value()

        speed_of_sound = (gamma * gas_constant * temperature) ** 0.5
        self.bc_equivalent_speed_input.setValue(mach * speed_of_sound)

    def update_density_options(self, *args):

        model = self.density_model.currentText()

        # Constant density: allow manual input
        self.density_value_row.setVisible(
            model == "Constant"
        )

        # Information shown only for ideal gas
        self.ideal_gas_info.setVisible(
            model == "Ideal Gas"
        )

        


    def update_viscosity_options(self, *args):

        # Clear previous controls
        while self.viscosity_options_layout.count():
            item = self.viscosity_options_layout.takeAt(0)

            widget = item.widget()
            if widget:
                widget.deleteLater()

            elif item.layout():
                old_layout = item.layout()
                while old_layout.count():
                    child = old_layout.takeAt(0)
                    if child.widget():
                        child.widget().deleteLater()

        model = self.viscosity_model.currentText()

        # Constant viscosity: show input
        if model == "Constant":

            self.viscosity_value = QDoubleSpinBox()
            self.viscosity_value.setObjectName("MaterialInput")
            self.viscosity_value.setRange(1e-9, 1e9)
            self.viscosity_value.setDecimals(10)
            self.viscosity_value.setValue(1.7894e-5)
            

            form = QFormLayout()
            form.addRow("Viscosity (kg/(m·s)):", self.viscosity_value)

            self.viscosity_options_layout.addLayout(form)

        # Sutherland model: reference viscosity, temperature and Sutherland constant
        elif model == "Sutherland":
            self.sutherland_ref_viscosity = QDoubleSpinBox()
            self.sutherland_ref_viscosity.setRange(1e-12, 1e3)
            self.sutherland_ref_viscosity.setDecimals(12)
            self.sutherland_ref_viscosity.setValue(1.7894e-5)
            

            form = QFormLayout()
            form.addRow("Reference Viscosity μref (kg/(m·s)):", self.sutherland_ref_viscosity)

            self.viscosity_options_layout.addLayout(form)
        elif model == "Power Law":
            self.power_ref_viscosity = QDoubleSpinBox()
            self.power_ref_viscosity.setRange(1e-12, 1e3)
            self.power_ref_viscosity.setDecimals(12)
            self.power_ref_viscosity.setValue(1.7894e-5)
            

            form = QFormLayout()
            form.addRow("Reference Viscosity (kg/(m·s)):", self.power_ref_viscosity)

            self.viscosity_options_layout.addLayout(form)
        # No additional input fields
        else:
            info = QLabel(
                f"{model} viscosity selected."
            )
            info.setObjectName("SettingDescription")
            self.viscosity_options_layout.addWidget(info)


    ## BOUNDARY CONDITIONS ##

    def create_boundary_conditions_page(self):

        page = QWidget()
        page.setObjectName("ContentPage")

        layout = QVBoxLayout(page)
        layout.setContentsMargins(25, 15, 25, 15)
        layout.setSpacing(10)

        # ===
        # HEADING
        # ===

        heading = QLabel("Boundary Conditions")
        heading.setObjectName("PageHeading")
        layout.addWidget(heading)

        description = QLabel(
            "Select a boundary zone and configure its boundary condition."
        )
        description.setObjectName("PageDescription")
        layout.addWidget(description)

        # Global operating/reference conditions
        operating_group = QGroupBox("Operating Pressure")
        operating_group.setObjectName("SettingsCard")
        operating_form = QFormLayout(operating_group)
        operating_form.setContentsMargins(12, 10, 12, 10)
        self.operating_pressure = QDoubleSpinBox()
        self.operating_pressure.setRange(0, 1e12)
        self.operating_pressure.setDecimals(3)
        self.operating_pressure.setValue(101325.0)
        
        self.operating_temperature = QDoubleSpinBox()
        self.operating_temperature.setRange(0.001, 1e6)
        self.operating_temperature.setDecimals(3)
        self.operating_temperature.setValue(288.15)
        
        operating_form.addRow("Operating Pressure (Pa):", self.operating_pressure)
        ##operating_form.addRow("Reference/Operating Temperature:", self.operating_temperature)
        layout.addWidget(operating_group)

        # ===
        # ZONE TABLE
        # ===

        zone_group = QGroupBox("")
        zone_group.setObjectName("SettingsCard")

        zone_layout = QVBoxLayout(zone_group)
        zone_layout.setContentsMargins(12, 18, 12, 12)
        zone_layout.setSpacing(8)

        self.bc_zone_table = QTableWidget()
        self.bc_zone_table.setObjectName("ZoneTable")

        self.bc_zone_table.setColumnCount(2)
        self.bc_zone_table.setHorizontalHeaderLabels([
            "Zone Name",
            "Boundary Type",
        ])

        self.bc_zone_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )

        self.bc_zone_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )

        self.bc_zone_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )

        self.bc_zone_table.verticalHeader().setVisible(False)

        self.bc_zone_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )

        self.bc_zone_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch
        )

        zone_layout.addWidget(self.bc_zone_table)

        layout.addWidget(zone_group, 3)

        # ===
        # SELECTED ZONE SETTINGS
        # ===

        self.bc_settings_group = QGroupBox(
            ""
        )
        self.bc_settings_group.setObjectName("SettingsCard")

        self.bc_settings_layout = QVBoxLayout(
            self.bc_settings_group
        )

        self.bc_settings_layout.setContentsMargins(
            12, 18, 12, 12
        )

        self.bc_settings_layout.setSpacing(8)

        self.bc_selected_zone_label = QLabel(
            "Select a boundary zone above."
        )
        self.bc_selected_zone_label.setObjectName("SettingTitle")

        self.bc_settings_layout.addWidget(
            self.bc_selected_zone_label
        )

        # Dynamic settings container
        self.bc_dynamic_container = QWidget()

        self.bc_dynamic_layout = QVBoxLayout(
            self.bc_dynamic_container
        )

        self.bc_dynamic_layout.setContentsMargins(0, 0, 0, 0)

        self.bc_settings_layout.addWidget(
            self.bc_dynamic_container
        )

        layout.addWidget(self.bc_settings_group, 2)

        # ===
        # DATA STORAGE
        # ===

        self.boundary_conditions = {}

        # Populate from the mesh reader
        self.populate_boundary_zone_table()

        # Signals
        self.bc_zone_table.cellClicked.connect(
            self.select_boundary_zone
        )

        return page
    
   
    def populate_boundary_zone_table(self):

        # Clear previous rows
        self.bc_zone_table.setRowCount(0)

        # Keep existing settings for zones that still exist
        old_conditions = getattr(
            self, "boundary_conditions", {}
        )

        self.boundary_conditions = {}

        zones = getattr(self, "boundary_zones", [])

        if not zones:
            print("No boundary zones available yet.")
            return

        for zone_id, zone_name in zones:

            row = self.bc_zone_table.rowCount()
            self.bc_zone_table.insertRow(row)

            # Zone name
            name_item = QTableWidgetItem(zone_name)

            name_item.setData(
                Qt.ItemDataRole.UserRole,
                zone_id
            )

            self.bc_zone_table.setItem(
                row, 0, name_item
            )

            # Default boundary type
            name_lower = zone_name.lower()

            if "farfield" in name_lower:
                default_type = "Pressure Far-Field"

            elif "aip" in name_lower:
                default_type = "Pressure Outlet"

            elif "inlet" in name_lower:
                default_type = "Velocity Inlet"

            elif "outlet" in name_lower:
                default_type = "Pressure Outlet"

            else:
                default_type = "Wall"

            # Preserve existing settings when possible
            previous = old_conditions.get(zone_name, {})

            selected_type = previous.get(
                "type", default_type
            )

            # Boundary type dropdown
            bc_combo = NoWheelComboBox()
            bc_combo.setObjectName("BoundaryTypeCombo")

            bc_combo.addItems([
                "Pressure Far-Field",
                "Velocity Inlet",
                "Pressure Outlet",
                "Mass-Flow outlet",
                "Outflow",
                "Wall",
                "Symmetry",
            ])

            bc_combo.setCurrentText(selected_type)

            self.bc_zone_table.setCellWidget(
                row, 1, bc_combo
            )

            # Restore or initialize zone settings
            self.boundary_conditions[zone_name] = {
                "zone_id": zone_id,
                "type": selected_type,
                "mach": previous.get("mach", 2.6),
                "velocity": previous.get("velocity", 100.0),
                "gauge_pressure": previous.get("gauge_pressure", 0.0),
                "temperature": previous.get("temperature", 288.15),
                "mass_flow_rate": previous.get("mass_flow_rate", 1.0),


            }

            # Connect dropdown
            bc_combo.currentTextChanged.connect(
                lambda bc_type, r=row:
                    self.boundary_type_changed(r, bc_type)
            )

        print(
            f"Boundary Conditions table populated: "
            f"{len(zones)} zones"
        )

    
    def boundary_type_changed(self, row, bc_type):

        name_item = self.bc_zone_table.item(row, 0)

        if name_item is None:
            return

        zone_name = name_item.text()

        self.boundary_conditions[zone_name]["type"] = bc_type
        self.refresh_report_definitions()

        # If this is the selected zone, refresh its settings
        if self.bc_zone_table.currentRow() == row:
            self.show_boundary_settings(zone_name)

    
    def select_boundary_zone(self, row, column):

        name_item = self.bc_zone_table.item(row, 0)

        if name_item is None:
            return

        zone_name = name_item.text()

        self.show_boundary_settings(zone_name)

    
    def show_boundary_settings(self, zone_name):

        # Clear existing controls
        while self.bc_dynamic_layout.count():

            item = self.bc_dynamic_layout.takeAt(0)

            widget = item.widget()

            if widget:
                widget.deleteLater()

            elif item.layout():
                old_layout = item.layout()

                while old_layout.count():
                    child = old_layout.takeAt(0)

                    if child.widget():
                        child.widget().deleteLater()

        settings = self.boundary_conditions[zone_name]

        bc_type = settings["type"]

        self.bc_selected_zone_label.setText(
            f"{zone_name}  |  {bc_type}"
        )

        form = QFormLayout()
        form.setSpacing(8)

        # ===
        # PRESSURE FAR-FIELD
        # ===

        if bc_type == "Pressure Far-Field":

            self.bc_mach_input = QDoubleSpinBox()
            self.bc_mach_input.setObjectName("MaterialInput")
            self.bc_mach_input.setRange(0.0, 100.0)
            self.bc_mach_input.setDecimals(5)
            self.bc_mach_input.setValue(
                settings.get("mach", 2.6)
            )

            self.bc_pressure_input = QDoubleSpinBox()
            self.bc_pressure_input.setObjectName("MaterialInput")
            self.bc_pressure_input.setRange(-1e9, 1e12)
            self.bc_pressure_input.setDecimals(4)
            self.bc_pressure_input.setValue(
                settings.get("gauge_pressure", 0.0)
            )


            self.bc_temperature_input = QDoubleSpinBox()
            self.bc_temperature_input.setObjectName("MaterialInput")
            self.bc_temperature_input.setRange(0.001, 1e6)
            self.bc_temperature_input.setDecimals(3)
            self.bc_temperature_input.setValue(
                settings.get("temperature", 288.15)
            )
            

            form.addRow("Mach Number:", self.bc_mach_input)
            form.addRow("Gauge Pressure (Pa):", self.bc_pressure_input)
            form.addRow("Temperature (K):", self.bc_temperature_input)

        # ===
        # VELOCITY INLET
        # ===

        elif bc_type == "Velocity Inlet":

            # Check selected density model
            density_model = self.density_model.currentText()

            # Ideal Gas: show Mach Number
            if density_model == "Ideal Gas":

                self.bc_mach_input = QDoubleSpinBox()
                self.bc_mach_input.setObjectName("MaterialInput")
                self.bc_mach_input.setRange(0.0, 100.0)
                self.bc_mach_input.setDecimals(5)
                self.bc_mach_input.setValue(
                    settings.get("mach", 1)
                )

                form.addRow("Mach Number:", self.bc_mach_input)

                # Display the equivalent velocity calculated from Mach number.
                self.bc_equivalent_speed_input = QDoubleSpinBox()
                self.bc_equivalent_speed_input.setObjectName("MaterialInput")
                self.bc_equivalent_speed_input.setRange(0.0, 1e7)
                self.bc_equivalent_speed_input.setDecimals(3)
                
                self.bc_equivalent_speed_input.setReadOnly(True)
                form.addRow("Equivalent Speed (m/s):", self.bc_equivalent_speed_input)

            # Constant / Incompressible Ideal Gas: show Velocity
            else:

                self.bc_velocity_input = QDoubleSpinBox()
                self.bc_velocity_input.setObjectName("MaterialInput")
                self.bc_velocity_input.setRange(0.0, 1e6)
                self.bc_velocity_input.setDecimals(4)
                self.bc_velocity_input.setValue(
                    settings.get("velocity", 100.0)
                )
                

                form.addRow("Velocity (m/s):", self.bc_velocity_input)

            # Gauge Pressure
            self.bc_pressure_input = QDoubleSpinBox()
            self.bc_pressure_input.setObjectName("MaterialInput")
            self.bc_pressure_input.setRange(-1e9, 1e12)
            self.bc_pressure_input.setDecimals(4)
            self.bc_pressure_input.setValue(
                settings.get("gauge_pressure", 0.0)
            )
            

            # Temperature
            self.bc_temperature_input = QDoubleSpinBox()
            self.bc_temperature_input.setObjectName("MaterialInput")
            self.bc_temperature_input.setRange(0.001, 1e6)
            self.bc_temperature_input.setDecimals(3)
            self.bc_temperature_input.setValue(
                settings.get("temperature", 288.15)
            )
            self.bc_temperature_input.setSuffix(" K")

            form.addRow("Gauge Pressure (Pa):", self.bc_pressure_input)

            # Constant-density velocity inlets do not require a temperature.
            if density_model != "Constant":
                form.addRow("Temperature:", self.bc_temperature_input)

            if density_model == "Ideal Gas":
                self.update_equivalent_speed()
                self.bc_mach_input.valueChanged.connect(
                    self.update_equivalent_speed
                )
                self.bc_temperature_input.valueChanged.connect(
                    self.update_equivalent_speed
                )

        # ===
        # PRESSURE OUTLET
        # ===

        elif bc_type == "Pressure Outlet":

            self.bc_pressure_input = QDoubleSpinBox()
            self.bc_pressure_input.setObjectName("MaterialInput")
            self.bc_pressure_input.setRange(-1e9, 1e12)
            self.bc_pressure_input.setDecimals(4)
            self.bc_pressure_input.setValue(
                settings.get("gauge_pressure", 0.0)
            )
            

            self.bc_temperature_input = QDoubleSpinBox()
            self.bc_temperature_input.setObjectName("MaterialInput")
            self.bc_temperature_input.setRange(0.001, 1e6)
            self.bc_temperature_input.setDecimals(3)
            self.bc_temperature_input.setValue(
                settings.get("temperature", 288.15)
            )
            

            form.addRow("Gauge Pressure (Pa):", self.bc_pressure_input)
            form.addRow("Backflow Temperature (K):", self.bc_temperature_input)

        # ===
        # MASS-FLOW OUTLET
        # ===

        elif bc_type == "Mass-Flow outlet":
            self.bc_mass_flow_input = QDoubleSpinBox()
            self.bc_mass_flow_input.setObjectName("MaterialInput")
            self.bc_mass_flow_input.setRange(1e-12, 1e12)
            self.bc_mass_flow_input.setDecimals(6)
            self.bc_mass_flow_input.setValue(settings.get("mass_flow_rate", 1.0))
            
            form.addRow("Mass Flow Rate (kg/s):", self.bc_mass_flow_input)

        # ===
        # OTHER BOUNDARY TYPES
        # ===

        else:

            message = QLabel(
                f"{bc_type} selected.\n"
                "Additional settings for this boundary type "
                "can be configured later."
            )
            message.setObjectName("SettingDescription")
            message.setWordWrap(True)

            self.bc_dynamic_layout.addWidget(message)

        if bc_type in (
            "Pressure Far-Field",
            "Velocity Inlet",
            "Pressure Outlet",
            "Mass-Flow outlet",
        ):
            self.bc_dynamic_layout.addLayout(form)

            # Save values when changed
            for field, key in [
                ("bc_mach_input", "mach"),
                ("bc_velocity_input", "velocity"),
                ("bc_pressure_input", "gauge_pressure"),
                ("bc_temperature_input", "temperature"),
                ("bc_mass_flow_input", "mass_flow_rate"),
            ]:
                widget = getattr(self, field, None)

                if widget is not None:
                    # Connect only the inputs created for this zone.
                    # Capturing both the zone and key avoids late binding.
                    widget.valueChanged.connect(
                        lambda value, z=zone_name, k=key:
                            self.boundary_conditions[z].update({k: value})
                    )



    def update_density_options(self, *args):

        model = self.density_model.currentText()

        # Constant density: allow manual input
        self.density_value_row.setVisible(
            model == "Constant"
        )

        # Information shown only for ideal gas
        self.ideal_gas_info.setVisible(
            model == "Ideal Gas"
        )

        # Refresh selected boundary settings if a zone is selected
        if hasattr(self, "bc_zone_table"):

            row = self.bc_zone_table.currentRow()

            if row >= 0:
                name_item = self.bc_zone_table.item(row, 0)

                if name_item is not None:
                    zone_name = name_item.text()

                    if zone_name in self.boundary_conditions:
                        if self.boundary_conditions[zone_name]["type"] == "Velocity Inlet":
                            self.show_boundary_settings(zone_name)

    
    # ===
    # BROWSE MESH FILE
    # ===

    def browse_mesh_file(self):

        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Fluent Mesh",
            "",
            (
                "Fluent HDF5 Mesh (*.msh.h5);;"
                "Fluent Mesh (*.msh *.MSH);;"
                "All Files (*.*)"
            ),
        )

        if not file_path:
            return

        self.mesh_file_path = Path(file_path)

        self.mesh_path_input.setText(
            str(self.mesh_file_path)
        )

        # Clear previous results when a new file is selected
        self.zone_table.setRowCount(0)

        self.mesh_status_label.setText(
            "Status: Mesh selected. Click Read Mesh."
        )


    # ===
    # DECODE HDF5 STRING
    # ===
    @staticmethod
    def decode_hdf5_string(value):

        if isinstance(value, bytes):
            return value.decode(
                "utf-8",
                errors="replace"
            ).strip("\x00")

        return str(value).strip("\x00")


    # ===
    # EXTRACT BOUNDARY ZONES
    # ===
    @staticmethod
    def extract_boundary_zones(file_path):

        with h5py.File(file_path, "r") as f:

            base = "meshes/1/faces/zoneTopology"

            # Check required datasets
            id_path = f"{base}/id"
            name_path = f"{base}/name"

            if id_path not in f:
                raise KeyError(
                    f"Dataset not found: {id_path}"
                )

            if name_path not in f:
                raise KeyError(
                    f"Dataset not found: {name_path}"
                )

            # Read zone IDs
            zone_ids = f[id_path][()].reshape(-1)

            # Read zone names
            raw_names = f[name_path][()]

            names_text = MainWindow.decode_hdf5_string(
                raw_names.reshape(-1)[0]
            )

            # Split semicolon-separated names
            zone_names = [
                name.strip()
                for name in names_text.split(";")
            ]

            # Validate
            if len(zone_ids) != len(zone_names):
                raise ValueError(
                    f"Mismatch: {len(zone_ids)} IDs but "
                    f"{len(zone_names)} names."
                )

            # Exclude interior zones
            boundaries = [
                (int(zone_id), name)
                for zone_id, name in zip(
                    zone_ids,
                    zone_names
                )
                if name
                and not name.lower().startswith("interior")
            ]

            return boundaries


# ===
# READ MESH
# ===
    def read_mesh_file(self):

        # Check whether a file is selected
        if not self.mesh_file_path:

            QMessageBox.warning(
                self,
                "No Mesh Selected",
                "Please browse and select a mesh file first."
            )
            return

        # Check file exists
        if not self.mesh_file_path.is_file():

            QMessageBox.warning(
                self,
                "File Not Found",
                "The selected mesh file no longer exists."
            )
            return

        # Clear old results
        self.zone_table.setRowCount(0)

        self.mesh_status_label.setText(
            "Status: Reading mesh..."
        )

        self.read_mesh_button.setEnabled(False)

        try:

            # Extract zones
            boundaries = self.extract_boundary_zones(
                self.mesh_file_path
            )
            # Store zones for the entire application
            self.boundary_zones = boundaries

            # Refresh Boundary Conditions page if it exists
            if hasattr(self, "bc_zone_table"):
                self.populate_boundary_zone_table()
            self.refresh_report_definitions()

            # Display results
            self.zone_table.setRowCount(
                len(boundaries)
            )

            for row, (zone_id, name) in enumerate(boundaries):

                id_item = QTableWidgetItem(str(zone_id))
                name_item = QTableWidgetItem(name)

                id_item.setTextAlignment(
                    Qt.AlignmentFlag.AlignCenter
                )

                self.zone_table.setItem(
                    row, 0, id_item
                )

                self.zone_table.setItem(
                    row, 1, name_item
                )

            # Update status
            if boundaries:

                self.mesh_status_label.setText(
                    f"Status: Mesh read successfully | "
                    f"{len(boundaries)} boundary zones found"
                )

            else:

                self.mesh_status_label.setText(
                    "Status: Mesh read successfully | "
                    "No boundary face zones found"
                )

            print("\n--- Boundary Face Zones ---")

            for zone_id, name in boundaries:
                print(f"ID: {zone_id} | Name: {name}")

            print(
                f"\nTotal boundary face zones: "
                f"{len(boundaries)}"
            )
            

        except Exception as error:

            self.mesh_status_label.setText(
                "Status: Mesh reading failed"
            )

            QMessageBox.critical(
                self,
                "Mesh Reading Error",
                f"Error: {type(error).__name__}\n\n{error}"
            )

        finally:

            self.read_mesh_button.setEnabled(True)


    

    # ===
    # CREATE PLACEHOLDER PAGES
    # ===

    def create_page(self, name):

        page = QWidget()
        page.setObjectName("ContentPage")

        layout = QVBoxLayout(page)
        layout.setContentsMargins(35, 30, 35, 30)
        layout.setSpacing(15)

        # Page heading
        heading = QLabel(name)
        heading.setObjectName("PageHeading")
        layout.addWidget(heading)

        # Divider
        divider = QFrame()
        divider.setObjectName("PageDivider")
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setFixedHeight(1)
        layout.addWidget(divider)
        #
        # Solution Control and Methods
        #
        if name == "Control and Methods":
            self.create_control_methods_content(layout)
            return page
        
        # 
        # REPORT DEFINITIONS PAGE
        # 
        if name == "Report Definitions":
            self.create_report_definitions_content(layout)
            return page

        #=======
        # PARAMETRIC STUDY PAGE
        #=======
        if name == "Parametric Study":
            self.create_parametric_study_content(layout)
            return page

        if name == "Output Files":
            self.create_output_files_content(layout)
            return page

        if name == "Preview Journal":
            self.create_journal_preview_content(layout)
            return page

        #=======
        # OTHER PAGES
        #=======
        descriptions = {
            "Boundary Conditions":
                "Configure boundary conditions for your simulation.",

            "Materials":
                "Configure fluid and material properties.",

            "Solver Settings":
                "Configure solver, turbulence and energy settings.",

            "Parametric Study":
                "Configure and manage parametric studies.",
        }

        description = QLabel(
            descriptions.get(
                name,
                "Configure your simulation."
            )
        )

        description.setObjectName("PageDescription")
        description.setWordWrap(True)
        layout.addWidget(description)

        placeholder = QLabel(
            f"{name} interface will be added here."
        )

        placeholder.setObjectName("Placeholder")
        placeholder.setAlignment(
            Qt.AlignmentFlag.AlignCenter
        )

        layout.addWidget(placeholder, stretch=1)

        return page

    # PARAMETRIC STUDY

    def create_journal_preview_content(self, layout):
        description = QLabel()
        description.setWordWrap(True)
        description.setObjectName("PageDescription")
        layout.addWidget(description)

        action_row = QHBoxLayout()
        self.preview_journal_button = QPushButton("Preview Journal")
        self.preview_journal_button.setObjectName("PrimaryAction")
        self.preview_journal_button.setMinimumHeight(42)
        self.preview_journal_button.clicked.connect(self.preview_journal)
        action_row.addWidget(self.preview_journal_button)
        self.save_journal_button = QPushButton("Save Journal As…")
        self.save_journal_button.setObjectName("PrimaryAction")
        self.save_journal_button.setMinimumHeight(42)
        self.save_journal_button.setEnabled(False)
        self.save_journal_button.clicked.connect(self.save_journal_as)
        action_row.addWidget(self.save_journal_button)
        action_row.addStretch(1)
        layout.addLayout(action_row)

        self.journal_preview_status = QLabel(
            "Journal preview has not been generated."
        )
        self.journal_preview_status.setObjectName("PageDescription")
        layout.addWidget(self.journal_preview_status)

        self.journal_preview_editor = QPlainTextEdit()
        self.journal_preview_editor.setObjectName("JournalPreviewEditor")
        self.journal_preview_editor.setPlaceholderText(
            "Generated Fluent journal commands will appear here."
        )
        self.journal_preview_editor.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        layout.addWidget(self.journal_preview_editor, 1)

    def collect_journal_config(self):
        """Collect current GUI selections into plain data for the backend."""
        if not self.mesh_file_path:
            raise ValueError("Please select a mesh file first.")

        config = {
            "mesh_path": str(self.mesh_file_path),
            "solver": {
                "time": next(
                    name for name, button in self.time_options.items()
                    if button.isChecked()
                ),
                "solver": next(
                    name for name, button in self.solver_options.items()
                    if button.isChecked()
                ),
                "energy": self.energy_checkbox.isChecked(),
                "viscous_model": self.viscous_model.currentText(),
                "external_aero_favorable_conditions":
                    self.external_aero_checkbox.isChecked(),
            },
            "viscous_models": dict(self.viscous_models),
            "materials": self.get_material_settings(),
            "boundary_conditions": dict(self.boundary_conditions),
            "operating_conditions": {
                "operating_pressure": self.operating_pressure.value(),
                "reference_temperature": self.operating_temperature.value(),
            },
            "methods": (
                self.get_solution_method_settings()
                if hasattr(self, "scheme_combo") else {}
            ),
            "controls": (
                self.get_solution_control_settings()
                if hasattr(self, "gradient_combo") else {}
            ),
            "reports": self.get_report_settings(),
            "study": {
                "design": self.study_design.currentText(),
                "points": self.get_parametric_study_data(),
                "run_controls": self.get_parametric_run_controls(),
                "include_alpha_sweep": (
                    self.study_design.currentText() == "Sweep α (fixed β)"
                    or (
                        self.study_design.currentText() == "Sweep + custom α–β combinations"
                        and self.study_include_alpha_sweep.isChecked()
                    )
                ),
                "include_beta_sweep": (
                    self.study_design.currentText() == "Sweep β (fixed α)"
                    or (
                        self.study_design.currentText() == "Sweep + custom α–β combinations"
                        and self.study_include_beta_sweep.isChecked()
                    )
                ),
                "folder_parent_axis": (
                    "alpha"
                    if (
                        self.study_design.currentText() == "Sweep β (fixed α)"
                        or (
                            self.study_design.currentText() == "Sweep + custom α–β combinations"
                            and self.study_include_beta_sweep.isChecked()
                        )
                    )
                    else "beta"
                ),
            },

            "output": self.collect_output_settings(),
        }
        return config

    def collect_output_settings(self):
        """Read output selections from the Output Files page."""
        # First operating point always exports all three file types by default.
        base_types = ["cas", "dat", "encas"]
        study_types = [
            ext for ext, widget in (
                ("cas", self.output_study_cas),
                ("dat", self.output_study_dat),
                ("encas", self.output_study_encas),
            ) if widget.isChecked()
        ]
        study_points = self.get_parametric_study_data()
        base_case_available = self.study_design.currentText() != "Single operating point"
        create_base_case = base_case_available
        if create_base_case and not study_points:
            raise ValueError(
                "Add at least one parametric operating point before enabling first-point base-case exports."
            )
        if not study_types:
            raise ValueError("Select at least one file type for the remaining study cases.")

        return {
            "create_base_case_files": create_base_case,
            "base_case_file_types": base_types,
            "study_case_file_types": study_types,
            "continuity_convergence_criterion": self.output_continuity_convergence.value(),
            "ta_id": self.output_ta_id.text().strip(),
            "folder_name": self.output_folder_name.text().strip(),
            "journal_file_name": self.output_journal_name.text().strip(),
            "root_directory": self.output_root_directory.text().strip(),
        }

    def preview_journal(self):
        """Generate and display the journal text in this page."""
        try:
            config = self.collect_journal_config()
            generator = JournalGenerator(config)
            journal_text = generator.generate()
        except Exception as error:
            self.journal_preview_status.setText("Journal preview failed.")
            QMessageBox.warning(
                self, "Cannot Generate Preview",
                f"{type(error).__name__}:\\n{error}"
            )
            return

        self.journal_preview_editor.setPlainText(journal_text)
        self._generated_journal_text = journal_text
        self.save_journal_button.setEnabled(True)
        warning_count = len(generator.warnings)
        self.journal_preview_status.setText("Preview generated.")

    def save_slurm_file(self):

        hours = self.slurm_hours.value()
        minutes = self.slurm_minutes.value()
        seconds = self.slurm_seconds.value()

        # Format SLURM time as HH:MM:SS
        time_limit = f"{hours:02d}:{minutes:02d}:{seconds:02d}"

        email_username = self.slurm_email_username.text().strip()

        email_address = f"{email_username}"

        journal_file = self.output_journal_name.text().strip()

        if not journal_file:
            QMessageBox.warning(
                self,
                "Journal File Required",
                "Enter the Fluent journal filename."
            )
            return

        fluent_path = self.slurm_fluent_path.text().strip()

        if not fluent_path:
            QMessageBox.warning(
                self,
                "Fluent Path Required",
                "Enter the Fluent executable path."
            )
            return

        # =========================
        # GENERATE SLURM SCRIPT
        # =========================

        slurm_text = f"""#!/bin/bash
                
#SBATCH --ntasks-per-node=48
#SBATCH --nodes={self.slurm_nodes.value()}
#SBATCH --mem=120000
#SBATCH --licenses=fluent:1,hpcpack:3
#SBATCH --time={time_limit}
#SBATCH --partition={self.slurm_partition.currentText()}
#SBATCH --mail-user={email_address}
#SBATCH --mail-type=ALL

total_core_num=$(($SLURM_JOB_NUM_NODES*$SLURM_NTASKS_PER_NODE))

## fixed
HOSTSFILE=.hostlist-job$SLURM_JOB_ID

if [ "$SLURM_PROCID" == "0" ]; then
    srun -n $total_core_num hostname -f | sort > $HOSTSFILE

    time {fluent_path} {self.slurm_fluent_mode.text().strip()} -t $total_core_num -ssh -mpi={self.slurm_mpi.text().strip()} -cnf=$HOSTSFILE -pib -g -i {journal_file}

    rm -f $HOSTSFILE
fi

exit 0
"""

        # =========================
        # SAVE DIALOG
        # =========================

        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save SLURM File",
            "fpp.sh",
            "Shell Script (*.sh);;All Files (*)"
        )

        if not path:
            return

        if not path.lower().endswith(".sh"):
            path += ".sh"

        # =========================
        # WRITE FILE
        # =========================

        try:

            Path(path).write_text(
                slurm_text,
                encoding="utf-8"
            )

        except OSError as error:

            QMessageBox.critical(
                self,
                "Save Failed",
                f"Could not save SLURM file:\n{error}"
            )
            return

        QMessageBox.information(
            self,
            "SLURM File Saved",
            f"SLURM submission script saved successfully:\n\n{path}"
        )
    def save_journal_as(self):
        """Save the generated preview to a path selected by the user."""
        journal_text = getattr(self, "_generated_journal_text", None)
        if not journal_text:
            QMessageBox.information(self, "No journal", "Generate the preview first.")
            return

        suggested = "run_study.jou"
        if hasattr(self, "output_journal_name"):
            chosen = self.output_journal_name.text().strip()
            if chosen:
                suggested = chosen
                if not suggested.lower().endswith(".jou"):
                    suggested += ".jou"

        path, _ = QFileDialog.getSaveFileName(
            self, "Save Fluent Journal", suggested,
            "Fluent Journal (*.jou);;Text files (*.txt);;All files (*)"
        )
        if not path:
            return
        if not Path(path).suffix:
            path += ".jou"
        try:
            Path(path).write_text(journal_text, encoding="utf-8")
        except OSError as error:
            QMessageBox.critical(self, "Save Failed", f"Could not save journal:\\n{error}")
            return

        self.journal_preview_status.setText(f"Journal saved: {path}")
        QMessageBox.information(self, "Journal Saved", f"Saved successfully:\\n{path}")

    def create_output_files_content(self, layout):
        intro = QLabel(
            ""
        )
        intro.setWordWrap(True)
        intro.setObjectName("PageDescription")
        layout.addWidget(intro)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(16, 12, 16, 16)
        body_layout.setSpacing(18)

        # First operating point exports are fixed defaults (CAS, DAT, ENCAS)
        # and intentionally have no UI controls.

        convergence_group = QGroupBox("Convergence criteria")
        convergence_group.setObjectName("OutputGroup")
        convergence_form = QFormLayout(convergence_group)
        convergence_form.setContentsMargins(18, 18, 18, 14)
        convergence_form.setHorizontalSpacing(18)
        convergence_form.setVerticalSpacing(10)

        self.output_continuity_convergence = QDoubleSpinBox()
        self.output_continuity_convergence.setRange(1e-12, 1.0)
        self.output_continuity_convergence.setDecimals(12)
        self.output_continuity_convergence.setSingleStep(1e-5)
        self.output_continuity_convergence.setValue(1e-5)
        self.output_continuity_convergence.setToolTip(
            "Convergence threshold applied to the continuity residual only."
        )
        convergence_form.addRow(
            "Continuity residual target:", self.output_continuity_convergence
        )

        body_layout.addWidget(convergence_group)

        study_group = QGroupBox("Remaining study cases")
        study_group.setObjectName("OutputGroup")
        study_layout = QVBoxLayout(study_group)
        study_intro = QLabel(
            "Select the file types to output for every remaining sweep or custom operating point."
        )
        study_intro.setWordWrap(True)
        study_intro.setObjectName("PageDescription")
        study_layout.addWidget(study_intro)
        study_types_row = QHBoxLayout()
        self.output_study_cas = QCheckBox("Case (.cas)")
        self.output_study_dat = QCheckBox("Data (.dat)")
        self.output_study_encas = QCheckBox("Encas (.encas)")
        for check in (self.output_study_cas, self.output_study_dat, self.output_study_encas):
            check.setChecked(True)
            study_types_row.addWidget(check)
        study_types_row.addStretch(1)
        study_layout.addLayout(study_types_row)
        body_layout.addWidget(study_group)

        self.study_design.currentTextChanged.connect(self.output_update_path_preview)
        self.study_design.currentTextChanged.connect(self.output_update_path_preview)
        self.study_include_beta_sweep.toggled.connect(self.output_update_path_preview)
        directory_group = QGroupBox("Directory options")
        directory_group.setObjectName("OutputGroup")
        form = QFormLayout(directory_group)
        form.setContentsMargins(18, 22, 18, 18)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(14)

        self.output_ta_id = QLineEdit("1")
        self.output_ta_id.setPlaceholderText("Enter TA ID")
        self.output_ta_id.setMaxLength(20)
        self.output_folder_name = QLineEdit()
        self.output_folder_name.setPlaceholderText("Enter folder name")
        self.output_journal_name = QLineEdit("run_study.jou")
        self.output_journal_name.setPlaceholderText("Journal file name")

        form.addRow("TA ID", self.output_ta_id)
        form.addRow("Folder name", self.output_folder_name)
        form.addRow("Journal file name", self.output_journal_name)

        root_path_row = QHBoxLayout()
        self.output_root_directory = QLineEdit("/depo/users/home/1//")
        self.output_root_directory.setPlaceholderText("Root directory")
        self.output_browse_button = QPushButton("Browse…")
        root_path_row.addWidget(self.output_root_directory, 1)
        root_path_row.addWidget(self.output_browse_button)
        form.addRow("Root directory", root_path_row)
        body_layout.addWidget(directory_group)

        self.output_preview_path = QLabel()
        self.output_preview_path.setWordWrap(True)
        self.output_preview_path.setObjectName("PageDescription")
        body_layout.addWidget(self.output_preview_path)

        body_layout.addStretch(1)

        scroll.setWidget(body)
        layout.addWidget(scroll, 1)

        self.output_ta_id.textChanged.connect(self.output_update_default_root)
        self.output_root_directory.textChanged.connect(self.output_update_path_preview)
        self.output_folder_name.textChanged.connect(self.output_update_path_preview)
        self.output_browse_button.clicked.connect(self.output_choose_root)
        self.output_update_path_preview()

    def output_update_default_root(self, value):
        self.output_root_directory.setText(f"/depo/users/home/{value}//")

    def output_choose_root(self):
        selected = QFileDialog.getExistingDirectory(
            self, "Select root directory", self.output_root_directory.text()
        )
        if selected:
            self.output_root_directory.setText(selected)

    def output_update_path_preview(self, *args):
        root = self.output_root_directory.text().strip()
        folder = self.output_folder_name.text().strip()
        display_path = root.rstrip("/") + ("/" + folder if folder else "/[folder name]")

        design = self.study_design.currentText()
        beta_sweep = (
            design == "Sweep β (fixed α)"
            or (
                design == "Sweep + custom α–β combinations"
                and self.study_include_beta_sweep.isChecked()
            )
        )
        case_layout = (
            "a_<fixed α>/b_<β>"
            if beta_sweep
            else "b_<β>/a_<α>"
        )
        self.output_preview_path.setText(
            f"Output directory: {display_path}\n"
            f"Case folders: {case_layout}\n"
            "Force and moment report files are saved in the parent angle folder."
        )

    def output_save_configuration(self):
        folder = self.output_folder_name.text().strip()
        journal = self.output_journal_name.text().strip()
        if not folder:
            QMessageBox.warning(self, "Folder name required", "Enter a folder name.")
            return
        if not journal:
            QMessageBox.warning(self, "Journal name required", "Enter a journal file name.")
            return
        if "/" in folder or "\\\\" in folder:
            QMessageBox.warning(self, "Invalid folder name", "Use a folder name, not a path.")
            return
        if "/" in journal or "\\\\" in journal:
            QMessageBox.warning(self, "Invalid journal name", "Enter a file name, not a path.")
            return
        # First operating point always exports all three file types by default.
        base_types = ["cas", "dat", "encas"]
        study_types = [
            ext for ext, widget in (
                ("cas", self.output_study_cas),
                ("dat", self.output_study_dat),
                ("encas", self.output_study_encas),
            ) if widget.isChecked()
        ]
        if not study_types:
            QMessageBox.warning(self, "Select study-case files", "Choose at least one file type for the remaining study cases.")
            return
        study_points = self.get_parametric_study_data()
        base_case_available = self.study_design.currentText() != "Single operating point"
        create_base_case = base_case_available
        if create_base_case and not study_points:
            QMessageBox.warning(
                self, "No operating points",
                "Add at least one parametric operating point before enabling first-point base-case exports."
            )
            return
        self.output_settings = {
            "create_base_case_files": create_base_case,
            "base_case_file_types": base_types,
            "study_case_file_types": study_types,
            "continuity_convergence_criterion": self.output_continuity_convergence.value(),
            "ta_id": self.output_ta_id.text().strip(),
            "folder_name": folder,
            "journal_file_name": journal,
            "root_directory": self.output_root_directory.text().strip(),
        }
        QMessageBox.information(
            self, "Configuration saved",)

    def create_parametric_study_content(self, layout):
        intro = QLabel(
            "Build operating points for your study. Choose a single case, one-axis sweep, "
            "or define custom α–β pairs."
        )
        intro.setWordWrap(True)
        intro.setObjectName("PageDescription")
        layout.addWidget(intro)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(16, 12, 16, 16)
        body_layout.setSpacing(14)

        selection_box = QGroupBox("Study design")
        selection_form = QFormLayout(selection_box)
        self.study_design = QComboBox()
        self.study_design.addItems([
             "Sweep α (fixed β)","Single operating point",
            "Sweep β (fixed α)", "Custom α–β combinations",
            "Sweep + custom α–β combinations"
        ])
        selection_form.addRow("Study type", self.study_design)
        body_layout.addWidget(selection_box)

        # In the combined design, let the user choose which sweep axes to include.
        self.study_sweep_choice_box = QGroupBox("Select sweep(s) to include")
        sweep_choice_layout = QHBoxLayout(self.study_sweep_choice_box)
        self.study_include_alpha_sweep = QCheckBox("Include α sweep")
        self.study_include_beta_sweep = QCheckBox("Include β sweep")
        self.study_include_alpha_sweep.setChecked(True)
        self.study_include_beta_sweep.setChecked(False)
        sweep_choice_layout.addWidget(self.study_include_alpha_sweep)
        sweep_choice_layout.addWidget(self.study_include_beta_sweep)
        sweep_choice_layout.addStretch(1)
        body_layout.addWidget(self.study_sweep_choice_box)

        self.study_single_box = QGroupBox("Operating point")
        single_form = QFormLayout(self.study_single_box)
        self.study_alpha_value = QDoubleSpinBox()
        self.study_alpha_value.setRange(-90, 90); self.study_alpha_value.setDecimals(4)
        self.study_alpha_value.setSuffix(" °")
        self.study_beta_value = QDoubleSpinBox()
        self.study_beta_value.setRange(-90, 90); self.study_beta_value.setDecimals(4)
        self.study_beta_value.setSuffix(" °")
        single_form.addRow("Angle of attack, α", self.study_alpha_value)
        single_form.addRow("Sideslip angle, β", self.study_beta_value)
        body_layout.addWidget(self.study_single_box)

        self.study_alpha_sweep_box = QGroupBox("Angle-of-attack sweep · β held fixed")
        alpha_form = QFormLayout(self.study_alpha_sweep_box)
        self.study_alpha_start = QDoubleSpinBox(); self.study_alpha_start.setRange(-90, 90); self.study_alpha_start.setDecimals(4); self.study_alpha_start.setSuffix(" °")
        self.study_delta_alpha = QDoubleSpinBox(); self.study_delta_alpha.setRange(0.0001, 180); self.study_delta_alpha.setDecimals(4); self.study_delta_alpha.setValue(1); self.study_delta_alpha.setSuffix(" °")
        self.study_max_alpha = QDoubleSpinBox(); self.study_max_alpha.setRange(-90, 90); self.study_max_alpha.setDecimals(4); self.study_max_alpha.setValue(4); self.study_max_alpha.setSuffix(" °")
        self.study_sweep_beta = QDoubleSpinBox(); self.study_sweep_beta.setRange(-90, 90); self.study_sweep_beta.setDecimals(4); self.study_sweep_beta.setSuffix(" °")
        alpha_form.addRow("Starting α", self.study_alpha_start)
        alpha_form.addRow("Increment Δα", self.study_delta_alpha)
        alpha_form.addRow("Maximum α", self.study_max_alpha)
        alpha_form.addRow("Fixed β", self.study_sweep_beta)
        body_layout.addWidget(self.study_alpha_sweep_box)

        self.study_beta_sweep_box = QGroupBox("Sideslip sweep · α held fixed")
        beta_form = QFormLayout(self.study_beta_sweep_box)
        self.study_sweep_alpha = QDoubleSpinBox(); self.study_sweep_alpha.setRange(-90, 90); self.study_sweep_alpha.setDecimals(4); self.study_sweep_alpha.setSuffix(" °")
        self.study_beta_start = QDoubleSpinBox(); self.study_beta_start.setRange(-90, 90); self.study_beta_start.setDecimals(4); self.study_beta_start.setSuffix(" °")
        self.study_delta_beta = QDoubleSpinBox(); self.study_delta_beta.setRange(0.0001, 180); self.study_delta_beta.setDecimals(4); self.study_delta_beta.setValue(1); self.study_delta_beta.setSuffix(" °")
        self.study_max_beta = QDoubleSpinBox(); self.study_max_beta.setRange(-90, 90); self.study_max_beta.setDecimals(4); self.study_max_beta.setValue(4); self.study_max_beta.setSuffix(" °")
        beta_form.addRow("Fixed α", self.study_sweep_alpha)
        beta_form.addRow("Starting β", self.study_beta_start)
        beta_form.addRow("Increment Δβ", self.study_delta_beta)
        beta_form.addRow("Maximum β", self.study_max_beta)
        body_layout.addWidget(self.study_beta_sweep_box)

        self.study_custom_box = QGroupBox("Custom operating points")
        custom_layout = QVBoxLayout(self.study_custom_box)
        custom_hint = QLabel("Each row is one case. Enter only the α–β pairs you want to run.")
        custom_hint.setObjectName("PageDescription")
        custom_layout.addWidget(custom_hint)
        self.study_custom_table = QTableWidget(0, 2)
        self.study_custom_table.setHorizontalHeaderLabels(["α (deg)", "β (deg)"])
        self.study_custom_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.study_custom_table.verticalHeader().setVisible(False)
        self.study_custom_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.study_custom_table.setAlternatingRowColors(True)
        custom_layout.addWidget(self.study_custom_table)
        custom_buttons = QHBoxLayout()
        self.study_add_case_button = QPushButton("＋  Add case")
        self.study_remove_case_button = QPushButton("−  Remove selected")
        custom_buttons.addWidget(self.study_add_case_button)
        custom_buttons.addWidget(self.study_remove_case_button)
        custom_buttons.addStretch(1)
        custom_layout.addLayout(custom_buttons)
        body_layout.addWidget(self.study_custom_box)
        self.study_add_custom_row(0.0, 0.0)
        self.study_add_custom_row(2.0, 0.0)

        self.study_solve_box = QGroupBox("Run controls")
        self.study_solve_form = QFormLayout(self.study_solve_box)
        self.study_iterations = QSpinBox(); self.study_iterations.setRange(1, 100000000); self.study_iterations.setValue(500)
        self.study_solve_form.addRow("Number of iterations", self.study_iterations)
        self.study_num_time_steps = QSpinBox(); self.study_num_time_steps.setRange(1, 100000000); self.study_num_time_steps.setValue(1000)
        self.study_num_iterations_per_step = QSpinBox(); self.study_num_iterations_per_step.setRange(1, 100000000); self.study_num_iterations_per_step.setValue(20)
        self.study_time_step_size = QDoubleSpinBox(); self.study_time_step_size.setRange(1e-12, 1e9); self.study_time_step_size.setDecimals(8); self.study_time_step_size.setValue(0.001); self.study_time_step_size.setSuffix(" s")
        self.study_transient_rows = []
        for label, widget in [("Number of time steps", self.study_num_time_steps), ("Maximum iterations per time step", self.study_num_iterations_per_step), ("Time step size", self.study_time_step_size)]:
            self.study_solve_form.addRow(label, widget); self.study_transient_rows.append((label, widget))
        body_layout.addWidget(self.study_solve_box)

        self.output_settings = None

        self.study_status = QLabel("Ready to configure operating points.")
        self.study_status.setWordWrap(True)
        self.study_status.setObjectName("PageDescription")
        body_layout.addWidget(self.study_status)
        body_layout.addStretch(1)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)

        self.study_design.currentTextChanged.connect(self.update_parametric_study_view)
        self.study_include_alpha_sweep.toggled.connect(self.update_parametric_study_view)
        self.study_include_beta_sweep.toggled.connect(self.update_parametric_study_view)
        for widget in (self.study_alpha_value, self.study_beta_value, self.study_alpha_start, self.study_delta_alpha, self.study_max_alpha, self.study_sweep_beta, self.study_sweep_alpha, self.study_beta_start, self.study_delta_beta, self.study_max_beta):
            widget.valueChanged.connect(self.update_parametric_study_view)
        self.study_custom_table.itemChanged.connect(self.update_parametric_study_view)
        self.study_add_case_button.clicked.connect(lambda: self.study_add_custom_row())
        self.study_remove_case_button.clicked.connect(self.study_remove_custom_rows)
        for button in self.time_options.values():
            button.toggled.connect(self.update_parametric_study_view)
        self.update_parametric_study_view()

    def study_add_custom_row(self, alpha=None, beta=None):
        row = self.study_custom_table.rowCount()
        self.study_custom_table.insertRow(row)
        for col, value in enumerate((alpha, beta)):
            item = QTableWidgetItem("" if value is None else str(value))
            self.study_custom_table.setItem(row, col, item)

    def study_remove_custom_rows(self):
        rows = sorted({index.row() for index in self.study_custom_table.selectionModel().selectedRows()}, reverse=True)
        for row in rows:
            self.study_custom_table.removeRow(row)
        self.update_parametric_study_view()

    def _parametric_sweep_values(self, start, delta, maximum, axis):
        start, end, step = float(start), float(maximum), float(delta)
        if step <= 0:
            raise ValueError(f"Δ{axis} must be positive.")
        if end < start:
            raise ValueError(f"Maximum {axis} must be greater than or equal to starting {axis}.")
        n = int(round((end - start) / step))
        if abs(start + n * step - end) > max(1e-7, abs(end) * 1e-9):
            raise ValueError(f"The {axis} range must be divisible by its increment.")
        values = [round(start + i * step, 10) for i in range(n + 1)]
        if len(values) > 20001:
            raise ValueError(f"The {axis} sweep contains too many points.")
        return values

    def get_parametric_study_data(self):
        """Return operating points and internally calculated direction components."""
        import math
        design = self.study_design.currentText()
        sweep_custom = design == "Sweep + custom α–β combinations"
        pairs = []
        if design == "Single operating point":
            pairs = [(self.study_alpha_value.value(), self.study_beta_value.value())]
        include_alpha_sweep = (
            design == "Sweep α (fixed β)"
            or (sweep_custom and self.study_include_alpha_sweep.isChecked())
        )
        include_beta_sweep = (
            design == "Sweep β (fixed α)"
            or (sweep_custom and self.study_include_beta_sweep.isChecked())
        )
        if include_alpha_sweep:
            pairs.extend((a, self.study_sweep_beta.value()) for a in self._parametric_sweep_values(
                self.study_alpha_start.value(), self.study_delta_alpha.value(), self.study_max_alpha.value(), "α"))
        if include_beta_sweep:
            pairs.extend((self.study_sweep_alpha.value(), b) for b in self._parametric_sweep_values(
                self.study_beta_start.value(), self.study_delta_beta.value(), self.study_max_beta.value(), "β"))
        if design in ("Custom α–β combinations", "Sweep + custom α–β combinations"):
            for row in range(self.study_custom_table.rowCount()):
                a_item, b_item = self.study_custom_table.item(row, 0), self.study_custom_table.item(row, 1)
                if not a_item or not b_item or not a_item.text().strip() or not b_item.text().strip():
                    raise ValueError(f"Custom case row {row + 1} is incomplete.")
                try:
                    alpha, beta = float(a_item.text()), float(b_item.text())
                except ValueError:
                    raise ValueError(f"Custom case row {row + 1} must contain numeric angles.")
                if not (-90 <= alpha <= 90 and -90 <= beta <= 90):
                    raise ValueError(f"Angles in custom row {row + 1} must be between −90° and 90°.")
                pairs.append((alpha, beta))
            if design == "Custom α–β combinations" and not pairs:
                raise ValueError("Add at least one custom operating point.")
        # Merge identical operating points, including the alpha=beta=0 case.
        pairs = list(dict.fromkeys((round(float(a), 8), round(float(b), 8)) for a, b in pairs))
        if len(pairs) > 100000:
            raise ValueError("Study exceeds 100,000 operating points.")
        points = []
        for alpha, beta in pairs:
            ar, br = math.radians(alpha), math.radians(beta)
            x = -math.cos(ar) * math.cos(br)
            y = x * math.tan(br) / math.cos(ar)
            z = x * math.tan(ar)
            points.append({"alpha": float(alpha), "beta": float(beta), "x": x, "y": y, "z": z})
        return points

    def update_parametric_study_view(self, *args):
        design = self.study_design.currentText()
        self.study_single_box.setVisible(design == "Single operating point")
        sweep_custom = design == "Sweep + custom α–β combinations"
        self.study_sweep_choice_box.setVisible(sweep_custom)
        self.study_alpha_sweep_box.setVisible(
            design == "Sweep α (fixed β)"
            or (sweep_custom and self.study_include_alpha_sweep.isChecked())
        )
        self.study_beta_sweep_box.setVisible(
            design == "Sweep β (fixed α)"
            or (sweep_custom and self.study_include_beta_sweep.isChecked())
        )
        self.study_custom_box.setVisible(
            design in ("Custom α–β combinations", "Sweep + custom α–β combinations")
        )
        steady_selected = self.time_options["Steady"].isChecked()
        self.study_iterations.setVisible(steady_selected)
        item = self.study_solve_form.labelForField(self.study_iterations)
        if item: item.setVisible(steady_selected)
        for _, widget in self.study_transient_rows:
            widget.setVisible(not steady_selected)
            item = self.study_solve_form.labelForField(widget)
            if item: item.setVisible(not steady_selected)
        try:
            points = self.get_parametric_study_data()
            self.study_status.setText(f" Configuration valid · {len(points)} operating point(s)")
        except (ValueError, ZeroDivisionError) as exc:
            self.study_status.setText(f"Check configuration · {exc}")

    def get_parametric_run_controls(self):
        """Return run settings according to Steady/Transient Solver Settings."""
        if self.time_options["Steady"].isChecked():
            return {"time_formulation": "Steady", "iterations": self.study_iterations.value()}
        selected = next(name for name, button in self.time_options.items() if button.isChecked())
        return {"time_formulation": selected, "number_of_time_steps": self.study_num_time_steps.value(), "max_iterations_per_time_step": self.study_num_iterations_per_step.value(), "time_step_size": self.study_time_step_size.value()}


    def refresh_report_definitions(self):

        if hasattr(self, "report_definitions_widget"):

            self.report_definitions_widget.set_boundary_data(
                self.boundary_zones,
                self.boundary_conditions
            )




    # CONTROL AND METHODS PAGE


    def create_control_methods_content(self, layout):

        # ------------------------------------------------------
        # SCROLLABLE PAGE
        # ------------------------------------------------------

        self.control_methods_content = QWidget()

        self.control_methods_layout = QVBoxLayout(
            self.control_methods_content
        )

        self.control_methods_layout.setContentsMargins(
            5, 5, 5, 5
        )

        self.control_methods_layout.setSpacing(12)

        # ------------------------------------------------------
        # SOLUTION METHODS
        # ------------------------------------------------------

        self.solution_methods_group = QGroupBox(
            "Solution Methods"
        )

        methods_layout = QVBoxLayout(
            self.solution_methods_group
        )

        methods_layout.setContentsMargins(
            10, 12, 10, 12
        )

        methods_layout.setSpacing(10)

        
        # PRESSURE-VELOCITY COUPLING
  

        coupling_group = QGroupBox(
            "Pressure-Velocity Coupling"
        )

        coupling_layout = QFormLayout(coupling_group)

        # Scheme
        self.scheme_combo = NoWheelComboBox()

        self.scheme_combo.addItems([
            "Coupled",
            "SIMPLEC",
            "PISO",
            "SIMPLE"
        ])

        coupling_layout.addRow(
            "Scheme:", self.scheme_combo
        )

        # Flux Type
        self.flux_type_combo = NoWheelComboBox()

        self.flux_type_combo.addItems([
            "Rhie-Chow: distance based",
            "Rhie-Chow: momentum based"
        ])

        self.auto_select_checkbox = QCheckBox(
            "Auto Select"
        )

        flux_widget = QWidget()

        flux_layout = QHBoxLayout(flux_widget)

        flux_layout.setContentsMargins(0, 0, 0, 0)

        flux_layout.addWidget(
            self.flux_type_combo, 1
        )

        flux_layout.addWidget(
            self.auto_select_checkbox
        )

        coupling_layout.addRow(
            "Flux Type:", flux_widget
        )

        methods_layout.addWidget(coupling_group)
        # SPATIAL DISCRETIZATION
        

        spatial_group = QGroupBox(
            "Spatial Discretization"
        )

        spatial_layout = QFormLayout(spatial_group)

        # Gradient
        self.gradient_combo = NoWheelComboBox()

        self.gradient_combo.addItems([
            "Least Squares Cell Based",
            "Green-Gauss Cell Based",
            "Green-Gauss Node Based"
        ])

        spatial_layout.addRow(
            "Gradient:", self.gradient_combo
        )

        # Pressure
        self.pressure_combo = NoWheelComboBox()

        self.pressure_combo.addItems([
            "Standard",
            "Linear",
            "Second Order",
            "Body Force Weighted",
            "PRESTO!"
        ])

        self.pressure_combo.setCurrentText(
            "Second Order"
        )

        spatial_layout.addRow(
            "Pressure:", self.pressure_combo
        )

        # Density
        self.density_scheme_combo = NoWheelComboBox()

        self.density_scheme_combo.addItems([
            "First Order Upwind",
            "Second Order Upwind"
        ])

        self.density_scheme_combo.setCurrentText(
            "Second Order Upwind"
        )

        spatial_layout.addRow(
            "Density:", self.density_scheme_combo
        )

        # Momentum
        self.momentum_combo = NoWheelComboBox()

        self.momentum_combo.addItems([
            "First Order Upwind",
            "Second Order Upwind",
            "Third Order MUSCL",
            "QUICK"
        ])

        self.momentum_combo.setCurrentText(
            "Second Order Upwind"
        )

        spatial_layout.addRow(
            "Momentum:", self.momentum_combo
        )

        # Turbulence discretization schemes (model-specific visibility)
        scheme_options = [
            "First Order Upwind",
            "Second Order Upwind",
            "Third Order MUSCL",
            "QUICK",
        ]
        self.turbulence_scheme_widgets = {}

        # Turbulent Kinetic Energy (k)
        self.tke_combo = NoWheelComboBox()
        self.tke_combo.addItems(scheme_options)
        self.tke_combo.setCurrentText("Second Order Upwind")
        self.tke_label = QLabel("Turbulent Kinetic Energy:")
        spatial_layout.addRow(self.tke_label, self.tke_combo)
        self.turbulence_scheme_widgets["k"] = (self.tke_label, self.tke_combo)

        # Specific Dissipation Rate (omega)
        self.sdr_combo = NoWheelComboBox()
        self.sdr_combo.addItems(scheme_options)
        self.sdr_combo.setCurrentText("Second Order Upwind")
        self.sdr_label = QLabel("Specific Dissipation Rate:")
        spatial_layout.addRow(self.sdr_label, self.sdr_combo)
        self.turbulence_scheme_widgets["omega"] = (self.sdr_label, self.sdr_combo)

        # Turbulent Dissipation Rate (epsilon)
        self.epsilon_combo = NoWheelComboBox()
        self.epsilon_combo.addItems(scheme_options)
        self.epsilon_combo.setCurrentText("Second Order Upwind")
        self.epsilon_label = QLabel("Turbulent Dissipation Rate:")
        spatial_layout.addRow(self.epsilon_label, self.epsilon_combo)
        self.turbulence_scheme_widgets["epsilon"] = (self.epsilon_label, self.epsilon_combo)

        # Modified Turbulent Viscosity (nut)
        self.nut_combo = NoWheelComboBox()
        self.nut_combo.addItems(scheme_options)
        self.nut_combo.setCurrentText("Second Order Upwind")
        self.nut_label = QLabel("Modified Turbulent Viscosity:")
        spatial_layout.addRow(self.nut_label, self.nut_combo)
        self.turbulence_scheme_widgets["nut"] = (self.nut_label, self.nut_combo)

        # Energy
        self.energy_scheme_combo = NoWheelComboBox()

        self.energy_scheme_combo.addItems([
            "First Order Upwind",
            "Second Order Upwind",
            "Third Order MUSCL",
            "QUICK"
        ])

        self.energy_scheme_combo.setCurrentText(
            "Second Order Upwind"
        )

        self.energy_scheme_label = QLabel("Energy:")
        spatial_layout.addRow(
            self.energy_scheme_label, self.energy_scheme_combo
        )

        methods_layout.addWidget(spatial_group)

        # Show Energy discretization only when the Energy Equation is enabled
        self.energy_scheme_label.setVisible(self.energy_checkbox.isChecked())
        self.energy_scheme_combo.setVisible(self.energy_checkbox.isChecked())
        self.energy_checkbox.toggled.connect(
            self.update_energy_method_visibility
        )

        
        # ADDITIONAL SOLUTION OPTIONS
        

        self.warped_face_checkbox = QCheckBox(
            "Warped-Face Gradient Correction"
        )

        self.high_order_checkbox = QCheckBox(
            "High Order Term Relaxation"
        )

        # Defaults
        self.warped_face_checkbox.setChecked(False)
        self.high_order_checkbox.setChecked(False)

        # Always user-selectable for pressure-based steady and transient cases
        self.warped_face_checkbox.setEnabled(True)
        self.high_order_checkbox.setEnabled(True)

        methods_layout.addWidget(
            self.warped_face_checkbox
        )

        methods_layout.addWidget(
            self.high_order_checkbox
        )

        # Add Solution Methods to page
        self.control_methods_layout.addWidget(
            self.solution_methods_group
        )

        
        # SOLUTION CONTROLS
        

        self.solution_controls_group = QGroupBox(
            "Solution Controls"
        )

        controls_layout = QVBoxLayout(
            self.solution_controls_group
        )

        controls_layout.setContentsMargins(
            10, 12, 10, 12
        )

        controls_layout.setSpacing(8)

        # Pseudo-Time Method (steady pressure-based only)
        pseudo_time_group = QGroupBox("Pseudo-Time Method")
        pseudo_time_layout = QFormLayout(pseudo_time_group)

        self.pseudo_time_method_combo = NoWheelComboBox()
        self.pseudo_time_method_combo.addItems([
            "Off",
            "Global Time Step",
        ])

        pseudo_time_layout.addRow(
            "Method:", self.pseudo_time_method_combo
        )
        controls_layout.addWidget(pseudo_time_group)

        # P-V controls (steady pressure-based only)
        self.pv_controls_group = QGroupBox("P-V Controls")
        pv_form = QFormLayout(self.pv_controls_group)

        self.flow_courant_input = QLineEdit("200")
        self.flow_courant_input.setValidator(
            QDoubleValidator(0.0, 1e9, 6, self.flow_courant_input)
        )

        pv_form.addRow("Flow Courant Number:", self.flow_courant_input)

        controls_layout.addWidget(self.pv_controls_group)

        # Relaxation factors
        self.relaxation_defaults = {
            "Pressure": 0.5,
            "Momentum": 0.5,
            "Density": 1.0,
            "Body Forces": 1.0,
            "Turbulent Kinetic Energy": 0.8,
            "Specific Dissipation Rate": 0.8,
            "Turbulent Dissipation Rate": 0.8,
            "Modified Turbulent Viscosity": 0.8,
            "Energy": 0.75,
            "Turbulent Viscosity": 1.0,
        }

        self.relaxation_inputs = {}
        self.relaxation_labels = {}

        for name, value in self.relaxation_defaults.items():
            label = QLabel(name)
            edit = QLineEdit(str(value))
            edit.setValidator(QDoubleValidator(0.0, 1.0, 6, edit))
            edit.setMaximumWidth(400)
            controls_layout.addWidget(label)
            controls_layout.addWidget(edit)
            self.relaxation_labels[name] = label
            self.relaxation_inputs[name] = edit

            if name == "Energy":
                self.energy_relaxation_label = label
                self.energy_relaxation_input = edit
                label.setVisible(self.energy_checkbox.isChecked())
                edit.setVisible(self.energy_checkbox.isChecked())

        self.energy_checkbox.toggled.connect(
            self.update_energy_control_visibility
        )

        # ------------------------------------------------------
        # DEFAULT BUTTON
        # ------------------------------------------------------

        self.relaxation_default_button = QPushButton(
            "Default"
        )

        self.relaxation_default_button.clicked.connect(
            self.reset_relaxation_defaults
        )

        controls_layout.addWidget(
            self.relaxation_default_button,
            alignment=Qt.AlignmentFlag.AlignLeft
        )

        self.control_methods_layout.addWidget(
            self.solution_controls_group
        )

        self.control_methods_layout.addStretch()

        
        # SCROLL AREA
        

        self.control_methods_scroll = QScrollArea()

        self.control_methods_scroll.setWidgetResizable(
            True
        )

        self.control_methods_scroll.setFrameShape(
            QFrame.Shape.NoFrame
        )

        self.control_methods_scroll.setWidget(
            self.control_methods_content
        )

        layout.addWidget(
            self.control_methods_scroll
        )

        
        # INITIAL STATE
        

        self.update_solution_methods_state()
        self.update_turbulence_controls()
        self.viscous_model.currentTextChanged.connect(
            self.update_turbulence_controls
        )

        # Listen for solver and time-formulation selection changes
        for button in self.solver_options.values():
            button.toggled.connect(
                self.update_solution_methods_state
            )

        for button in self.time_options.values():
            button.toggled.connect(
                self.update_solution_methods_state
            )
        self.pseudo_time_method_combo.currentTextChanged.connect(
            self.update_solution_methods_state
        )


   
    def update_energy_method_visibility(self, enabled):
        if hasattr(self, "energy_scheme_label"):
            self.energy_scheme_label.setVisible(enabled)
            self.energy_scheme_combo.setVisible(enabled)

    def update_energy_control_visibility(self, enabled):
        if hasattr(self, "energy_relaxation_label"):
            self.energy_relaxation_label.setVisible(enabled)
            self.energy_relaxation_input.setVisible(enabled)

    def update_turbulence_controls(self, *args):
        if not hasattr(self, "viscous_model"):
            return

        model = self.viscous_model.currentText().lower()
        is_sa = "spalart" in model
        is_kepsilon = "epsilon" in model or "k-e" in model

        if is_sa:
            visible_variables = {"nut"}
        elif is_kepsilon:
            visible_variables = {"k", "epsilon"}
        else:
            visible_variables = {"k", "omega"}

        for variable, (label, combo) in self.turbulence_scheme_widgets.items():
            visible = variable in visible_variables
            label.setVisible(visible)
            combo.setVisible(visible)

        turbulence_urf_names = {
            "k": "Turbulent Kinetic Energy",
            "omega": "Specific Dissipation Rate",
            "epsilon": "Turbulent Dissipation Rate",
            "nut": "Modified Turbulent Viscosity",
        }

        for variable, name in turbulence_urf_names.items():
            visible = variable in visible_variables
            if name in self.relaxation_inputs:
                self.relaxation_labels[name].setVisible(visible)
                self.relaxation_inputs[name].setVisible(visible)
            sa_visible = is_sa
            self.relaxation_labels["Turbulent Viscosity"].setVisible(sa_visible)
            self.relaxation_inputs["Turbulent Viscosity"].setVisible(sa_visible)

# SOLUTION METHODS STATE
   

    def update_solution_methods_state(self):

        if not hasattr(self, "solution_methods_group"):
            return

        selected_solver = next(
            (
                name
                for name, button in self.solver_options.items()
                if button.isChecked()
            ),
            None
        )

        is_pressure_based = (
            selected_solver == "Pressure-Based"
        )

        self.solution_methods_group.setEnabled(
            is_pressure_based
        )

        self.solution_controls_group.setEnabled(
            is_pressure_based
        )

        selected_time = next(
            (name for name, button in self.time_options.items()
             if button.isChecked()),
            None
        )
        is_steady_pressure_based = (
            is_pressure_based and selected_time == "Steady"
        )

        if hasattr(self, "pseudo_time_method_combo"):
            self.pseudo_time_method_combo.setEnabled(is_steady_pressure_based)
        if hasattr(self, "pv_controls_group"):
            self.pv_controls_group.setVisible(is_steady_pressure_based)
        if hasattr(self, "flow_courant_input"):
            pseudo_on = self.pseudo_time_method_combo.currentText() != "Off"
            self.flow_courant_input.setVisible(not pseudo_on)
            # Hide its label too (the form layout label is found by its text).
            flow_label = self.pv_controls_group.layout().labelForField(self.flow_courant_input)
            if flow_label:
                flow_label.setVisible(not pseudo_on)

        # Do not reset checkbox selections here.
        # Do not disable them based on Steady/Transient.


   
    # RESET RELAXATION FACTORS
   

    def reset_relaxation_defaults(self):

        for name, value in self.relaxation_defaults.items():

            self.relaxation_inputs[name].setText(
                str(value)
            )


   
    # GET SOLUTION CONTROL SETTINGS
   


    def get_solution_control_settings(self):

        settings = {}

        for name, edit in self.relaxation_inputs.items():

            value = edit.text().strip()

            if not value:
                raise ValueError(
                    f"{name} relaxation factor is empty."
                )

            settings[name] = float(value)

        # Map GUI values to the keys expected by JournalGenerator
        settings["explicit_pressure_urf"] = settings["Pressure"]
        settings["explicit_momentum_urf"] = settings["Momentum"]

        settings["pseudo_time_method"] = (
            self.pseudo_time_method_combo.currentText()
        )

        settings["flow_courant"] = float(
            self.flow_courant_input.text() or 200
        )

        return settings


   
    # GET SOLUTION METHOD SETTINGS
   

    def get_solution_method_settings(self):

        return {
            "scheme": self.scheme_combo.currentText(),

            "flux_type": self.flux_type_combo.currentText(),

            "auto_select":
                self.auto_select_checkbox.isChecked(),

            "gradient":
                self.gradient_combo.currentText(),

            "pressure":
                self.pressure_combo.currentText(),

            "density":
                self.density_scheme_combo.currentText(),

            "momentum":
                self.momentum_combo.currentText(),

            "turbulent_kinetic_energy":
                self.tke_combo.currentText(),

            "specific_dissipation_rate":
                self.sdr_combo.currentText(),

            "turbulent_dissipation_rate":
                self.epsilon_combo.currentText(),

            "nut":
                self.nut_combo.currentText(),

            "energy":
                self.energy_scheme_combo.currentText(),

            "warped_face_gradient_correction":
                self.warped_face_checkbox.isChecked(),

            "high_order_term_relaxation":
                self.high_order_checkbox.isChecked(),
        }



    # ===
    # REPORT DEFINITIONS
    # ===

    def create_report_definitions_content(self, layout):

        description = QLabel(
            "Configure force and moment report definitions."
        )
        description.setObjectName("PageDescription")
        layout.addWidget(description)

        # -----------------------------------
        # REFERENCE VALUES
        # -----------------------------------
        ref_group = QGroupBox("REFERENCE VALUES")
        ref_group.setObjectName("SettingsCard")

        ref_form = QFormLayout(ref_group)

        self.compute_from_combo = QComboBox()
        self.compute_from_combo.setObjectName("SolverComboBox")

        ref_form.addRow(
            "Compute From:",
            self.compute_from_combo
        )

        layout.addWidget(ref_group)

        # -----------------------------------
        # REPORT DEFINITIONS
        # -----------------------------------
        reports_group = QGroupBox("REPORT DEFINITIONS")
        reports_group.setObjectName("SettingsCard")

        reports_layout = QVBoxLayout(reports_group)

        reports_layout.addWidget(
            QLabel("Select the report definitions to generate:")
        )

        self.report_definition_names = [
            "Fx", "Fy", "Fz",
            "Mx", "My", "Mz"
        ]

        self.report_definition_checkboxes = {}

        self.report_definitions_layout = QVBoxLayout()

        for name in self.report_definition_names:

            cb = QCheckBox(name)
            cb.setChecked(True)

            self.report_definition_checkboxes[name] = cb

            self.report_definitions_layout.addWidget(cb)

            cb.toggled.connect(
                lambda checked, n=name:
                self._report_definition_toggled(n, checked)
            )

        reports_layout.addLayout(
            self.report_definitions_layout
        )

        # -----------------------------------
        # WALL ZONES
        # -----------------------------------
        reports_layout.addWidget(
            QLabel("Select wall zones included in reports:")
        )

        self.report_wall_list = QGridLayout()

        self.report_wall_container = QWidget()
        self.report_wall_container.setLayout(
            self.report_wall_list
        )

        reports_layout.addWidget(
            self.report_wall_container
        )

        layout.addWidget(reports_group, 1)

        # -----------------------------------
        # CUSTOM REPORTS
        # -----------------------------------
        custom_group = QGroupBox("CUSTOM REPORTS")
        custom_group.setObjectName("SettingsCard")
        custom_layout = QVBoxLayout(custom_group)

        custom_buttons = QHBoxLayout()
        self.add_custom_report_button = QPushButton("+ Add New Report")
        self.add_custom_report_button.setObjectName("PrimaryAction")
        self.edit_custom_report_button = QPushButton("Edit")
        self.delete_custom_report_button = QPushButton("Delete")
        self.edit_custom_report_button.setEnabled(False)
        self.delete_custom_report_button.setEnabled(False)
        custom_buttons.addWidget(self.add_custom_report_button)
        custom_buttons.addWidget(self.edit_custom_report_button)
        custom_buttons.addWidget(self.delete_custom_report_button)
        custom_buttons.addStretch()
        custom_layout.addLayout(custom_buttons)

        self.custom_reports_table = QTableWidget(0, 3)
        self.custom_reports_table.setHorizontalHeaderLabels(["Report Name", "Report Type", "Boundaries"])
        self.custom_reports_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.custom_reports_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.custom_reports_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.custom_reports_table.verticalHeader().setVisible(False)
        self.custom_reports_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.custom_reports_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.custom_reports_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.custom_reports_table.setAlternatingRowColors(True)
        custom_layout.addWidget(self.custom_reports_table)
        layout.addWidget(custom_group)

        self.custom_reports = []
        self.add_custom_report_button.clicked.connect(self.add_custom_report)
        self.edit_custom_report_button.clicked.connect(self.edit_custom_report)
        self.delete_custom_report_button.clicked.connect(self.delete_custom_report)
        self.custom_reports_table.itemSelectionChanged.connect(self._custom_report_selection_changed)

        # -----------------------------------
        # SETTINGS STORAGE
        # -----------------------------------
        self.selected_compute_from = None

        self.selected_report_walls = set()

        # Zones previously detected as walls
        self._known_report_walls = set()

        # Enabled report definitions
        self.report_definitions_enabled = {
            name: True
            for name in self.report_definition_names
        }

        self._report_wall_checkboxes = {}

        self._report_ui_loading = False

        # -----------------------------------
        # SIGNALS
        # -----------------------------------
        self.compute_from_combo.currentTextChanged.connect(
            self._compute_from_changed
        )

        # Initial population
        self._refresh_compute_from()
        self._sync_report_zone_choices()


    # ===
    # REFERENCE VALUE
    # ===

    def _compute_from_changed(self, text):

        self.selected_compute_from = text or None


    # ===
    # REPORT DEFINITION TOGGLE
    # ===

    def _report_definition_toggled(self, name, checked):

        self.report_definitions_enabled[name] = checked


    # ===
    # GET WALL ZONES
    # ===

    def _eligible_wall_names(self):

        result = []

        for zone_id, name in getattr(
            self, "boundary_zones", []
        ):

            bc = getattr(
                self, "boundary_conditions", {}
            ).get(name, {})

            if bc.get("type") == "Wall":
                result.append(name)

        return result


    # ===
    # SYNC WALL ZONES
    # ===

    def _sync_report_zone_choices(self):

        # All boundary zone names from the mesh
        all_zones = [
            name
            for _, name in getattr(
                self, "boundary_zones", []
            )
        ]

        # Zones currently assigned as Wall
        eligible_walls = set(
            self._eligible_wall_names()
        )

        # Newly assigned wall zones
        new_walls = (
            eligible_walls - self._known_report_walls
        )

        # Automatically select newly detected walls
        self.selected_report_walls.update(new_walls)

        # Remove zones that are no longer walls
        self.selected_report_walls.intersection_update(
            eligible_walls
        )

        self._known_report_walls = eligible_walls

        self._rebuild_report_wall_list(all_zones)


    # ===
    # REBUILD WALL ZONE UI
    # ===

    def _rebuild_report_wall_list(self, all_zones=None):

        if not hasattr(self, "report_wall_list"):
            return

        if all_zones is None:
            all_zones = [
                name
                for _, name in getattr(
                    self, "boundary_zones", []
                )
            ]

        # Clear previous checkbox widgets.
        existing_layout = self.report_wall_container.layout()
        while existing_layout.count():
            item = existing_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        grid = self.report_wall_list
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(5)
        self._report_wall_checkboxes = {}

        eligible_walls = set(
            self._eligible_wall_names()
        )

        if not all_zones:
            self.report_wall_list.addWidget(
                QLabel("No boundary zones available.")
            )
            return

        columns = 3
        for index, zone in enumerate(all_zones):

            cb = QCheckBox(zone)

            is_wall = zone in eligible_walls

            cb.setEnabled(is_wall)

            cb.setChecked(
                is_wall and zone in self.selected_report_walls
            )

            if not is_wall:
                cb.setToolTip(
                    "This zone is not currently assigned as Wall."
                )

            cb.toggled.connect(
                lambda checked, z=zone:
                self._set_report_zone(z, checked)
            )

            self.report_wall_list.addWidget(
                cb, index // columns, index % columns
            )

            self._report_wall_checkboxes[zone] = cb


    # ===
    # SET SELECTED REPORT WALL
    # ===

    def _set_report_zone(self, zone, checked):

        if self._report_ui_loading:
            return

        # Only allow actual wall zones
        if zone not in self._eligible_wall_names():
            return

        if checked:
            self.selected_report_walls.add(zone)
        else:
            self.selected_report_walls.discard(zone)


    # ===
    # REFRESH COMPUTE FROM
    # ===

    def _refresh_compute_from(self):

        if not hasattr(self, "compute_from_combo"):
            return

        current = self.compute_from_combo.currentText()

        self.compute_from_combo.blockSignals(True)

        self.compute_from_combo.clear()

        names = [
            name
            for _, name in getattr(
                self, "boundary_zones", []
            )
        ]

        self.compute_from_combo.addItems(names)

        # Prefer farfield, otherwise inlet
        preferred = next(
            (
                n for n in names
                if "farfield" in n.lower()
                and "far-field" in
                self.boundary_conditions.get(
                    n, {}
                ).get("type", "").lower()
            ),
            None
        )

        if preferred is None:

            preferred = next(
                (
                    n for n in names
                    if "inlet" in n.lower()
                    and "inlet" in
                    self.boundary_conditions.get(
                        n, {}
                    ).get("type", "").lower()
                ),
                None
            )

        choice = preferred or (
            current if current in names else ""
        )

        if choice in names:
            self.compute_from_combo.setCurrentIndex(
                names.index(choice)
            )
        else:
            self.compute_from_combo.setCurrentIndex(-1)

        self.compute_from_combo.blockSignals(False)

        self.selected_compute_from = choice or None


    # ===
    # CUSTOM REPORT CRUD
    # ===

    def _custom_report_selection_changed(self):
        selected = self.custom_reports_table.currentRow() >= 0
        self.edit_custom_report_button.setEnabled(selected)
        self.delete_custom_report_button.setEnabled(selected)

    def add_custom_report(self):
        dialog = AddCustomReportDialog(self.boundary_zones, parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        report = dialog.report_data
        reserved_names = {n.casefold() for n in self.report_definition_names}
        if report["name"].casefold() in reserved_names:
            QMessageBox.warning(self, "Reserved Report Name", "This name is reserved for a built-in report definition.")
            return
        if any(r["name"].casefold() == report["name"].casefold() for r in self.custom_reports):
            QMessageBox.warning(self, "Duplicate Report Name", "A custom report with this name already exists.")
            return
        self.custom_reports.append(report)
        self.refresh_custom_reports_table()

    def edit_custom_report(self):
        row = self.custom_reports_table.currentRow()
        if row < 0 or row >= len(self.custom_reports):
            return
        old_report = self.custom_reports[row]
        dialog = AddCustomReportDialog(self.boundary_zones, existing_report=old_report, parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        updated = dialog.report_data
        reserved_names = {n.casefold() for n in self.report_definition_names}
        if updated["name"].casefold() in reserved_names:
            QMessageBox.warning(self, "Reserved Report Name", "This name is reserved for a built-in report definition.")
            return
        if any(i != row and r["name"].casefold() == updated["name"].casefold() for i, r in enumerate(self.custom_reports)):
            QMessageBox.warning(self, "Duplicate Report Name", "A custom report with this name already exists.")
            return
        self.custom_reports[row] = updated
        self.refresh_custom_reports_table()
        self.custom_reports_table.selectRow(row)

    def delete_custom_report(self):
        row = self.custom_reports_table.currentRow()
        if row < 0 or row >= len(self.custom_reports):
            return
        report = self.custom_reports[row]
        answer = QMessageBox.question(
            self, "Delete Custom Report",
            f"Delete the report '{report['name']}'?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        del self.custom_reports[row]
        self.refresh_custom_reports_table()

    def refresh_custom_reports_table(self):
        self.custom_reports_table.setRowCount(len(self.custom_reports))
        for row, report in enumerate(self.custom_reports):
            self.custom_reports_table.setItem(row, 0, QTableWidgetItem(report["name"]))
            self.custom_reports_table.setItem(row, 1, QTableWidgetItem(report["type"]))
            self.custom_reports_table.setItem(row, 2, QTableWidgetItem(", ".join(report["boundaries"])))
        self._custom_report_selection_changed()


    # ===
    # GET REPORT SETTINGS
    # ===

    def get_report_settings(self):

        selected_walls = [
            name
            for name in self._eligible_wall_names()
            if name in self.selected_report_walls
        ]

        return {
            "compute_from": (
                self.compute_from_combo.currentText() or None
            ),

            "definitions": dict(
                self.report_definitions_enabled
            ),

            "zones": selected_walls,
            "custom_reports": [dict(report) for report in self.custom_reports]
        }


    # ===
    # REFRESH REPORT DEFINITIONS
    # ===

    def refresh_report_definitions(self):

        if not hasattr(self, "compute_from_combo"):
            return

        self._sync_report_zone_choices()
        self._refresh_compute_from()


    # ===
    # NAVIGATION
    # ===
    def show_page(self, name):

        if name not in self.pages:
            return

        # Display selected page
        self.page_stack.setCurrentWidget(
            self.pages[name]
        )

        # Update navigation button styles
        for page_name, button in self.nav_buttons.items():

            is_active = page_name == name

            button.setProperty(
                "active",
                is_active,
            )

            button.style().unpolish(button)
            button.style().polish(button)
            button.update()

    # ===
    # APPLICATION STYLES
    # ===
    def apply_styles(self):
        # Force the application palette to dark regardless of Windows appearance.
        # This prevents Qt-native widgets/pages from becoming white in Windows Light Mode.
        app = QApplication.instance()
        if app is not None:
            # Use Fusion so Qt controls do not inherit Windows Light Mode styling.
            app.setStyle("Fusion")
            dark_palette = QPalette()
            dark_palette.setColor(QPalette.ColorRole.Window, QColor("#000000"))
            dark_palette.setColor(QPalette.ColorRole.WindowText, QColor("#ffffff"))
            dark_palette.setColor(QPalette.ColorRole.Base, QColor("#101010"))
            dark_palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#181818"))
            dark_palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#202020"))
            dark_palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#ffffff"))
            dark_palette.setColor(QPalette.ColorRole.Text, QColor("#ffffff"))
            dark_palette.setColor(QPalette.ColorRole.Button, QColor("#202020"))
            dark_palette.setColor(QPalette.ColorRole.ButtonText, QColor("#ffffff"))
            dark_palette.setColor(QPalette.ColorRole.BrightText, QColor("#ffffff"))
            dark_palette.setColor(QPalette.ColorRole.Highlight, QColor("#0078D4"))
            dark_palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
            dark_palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#777777"))
            dark_palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#777777"))
            dark_palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor("#777777"))
            app.setPalette(dark_palette)

        self.setStyleSheet("""
            QCheckBox {
                color: white;
                spacing: 8px;
            }

            QCheckBox::indicator {
                width: 16px;
                height: 16px;
                border-radius: 3px;
            }

            QCheckBox::indicator:unchecked {
                background-color: #1E1E1E;
                border: 1px solid #666666;
            }

            QCheckBox::indicator:checked {
                background-color: #0078D4;
                border: 1px solid #0078D4;
            }
            QRadioButton::indicator:checked {
                background-color: #0078D4;
                border: 2px solid #0078D4;
            }
            QRadioButton::indicator:unchecked {
                background-color: #111111;
                border: 2px solid #666666;
            }
            QMainWindow {
                background-color: #000000;
            }

            QDialog#OutputSetupDialog {
                background-color: #15171b;
                color: #f1f3f5;
            }
            QLabel#OutputHeading {
                color: #f6f7f9;
                font-size: 19pt;
                font-weight: 650;
            }
            QLabel#OutputSubtitle, QLabel#OutputNote, QLabel#SectionCaption {
                color: #aeb6c2;
            }
            QGroupBox#OutputGroup {
                border: 1px solid #414854;
                border-radius: 10px;
                margin-top: 10px;
                padding-top: 10px;
                font-weight: 600;
            }
            QGroupBox#OutputGroup::title {
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 6px;
                color: #e5e9f0;
            }
            QDialog#OutputSetupDialog QLineEdit,
            QDialog#OutputSetupDialog QSpinBox {
                background: #22262d;
                color: #f6f7f9;
                border: 1px solid #495260;
                border-radius: 6px;
                padding: 7px 9px;
                min-height: 22px;
            }
            QDialog#OutputSetupDialog QPushButton {
                background: #2a3039;
                color: #f1f3f5;
                border: 1px solid #4b5563;
                border-radius: 7px;
                padding: 8px 15px;
                min-height: 22px;
            }
            QPushButton#PrimaryAction {
                background: #1769d2;
                color: #ffffff;
                border: 1px solid #2b7ce5;
                border-radius: 7px;
                padding: 9px 18px;
                font-weight: 600;
            }
            QPushButton#PrimaryAction:hover {
                background: #2479e6;
            }
            QPlainTextEdit#JournalPreviewEditor {
                background: #171a20;
                color: #e6eaf0;
                border: 1px solid #414854;
                border-radius: 8px;
                padding: 10px;
                selection-background-color: #285d9e;
                font-family: Consolas, 'Courier New', monospace;
            }
            QDialog#OutputSetupDialog QPushButton#PrimaryAction {
                background: #1769d2;
                border-color: #2b7ce5;
                font-weight: 600;
                min-width: 120px;
            }
            QDialog#OutputSetupDialog QPushButton#PrimaryAction:hover {
                background: #2479e6;
            }
            QDialog#OutputSetupDialog QPushButton#SecondaryAction:hover {
                background: #38414e;
            }
            QDialog#OutputSetupDialog QCheckBox {
                color: #e6eaf0;
                spacing: 9px;
                padding: 5px 0;
            }

            QWidget {
                font-family: "Segoe UI";
                font-size: 10pt;
            }

            /* =
               SIDEBAR
               = */

            QFrame#Sidebar {
                background-color: #000000;
                border-right: 5px solid #303030;
            }

            QLabel#SidebarLogo {
                background-color: transparent;
                color: #ffffff;
                font-size: 10pt;
            }

            QPushButton#NavButton {
                background-color: transparent;
                color: #bdbdbd;
                border: none;
                border-left: 5px solid transparent;
                border-radius: 4px;
                text-align: left;
                padding-left: 18px;
                font-size: 10pt;
            }

            QPushButton#NavButton:hover {
                background-color: #1c1c1c;
                color: #ffffff;
            }

            QPushButton#NavButton[active="true"] {
                background-color: #ffffff;
                color: #000000;
                border-left: 3px solid #ffffff;
                font-weight: bold;
            }

            QLabel#SidebarFooter {
                color: #666666;
                font-size: 8pt;
                padding: 8px;
                font-style: italic;
                font-weight: bold;
            }

            /* =
               TOP BAR
               = */

            QFrame#TopBar {
                background-color: #000000;
            }

            QLabel#AppTitle {
                color: #ffffff;
                font-size: 20pt;
                font-weight: bold;
            }

            QLabel#TopLogo {
                background-color: transparent;
                color: #ffffff;
                font-size: 20pt;
                font-weight: bold;
            }

            /* =
               CONTENT AREA
               = */

            QWidget#ContentPage {
                background-color: #000000;
            }

            QStackedWidget#PageStack {
                background-color: #000000;
            }

            QLabel#PageHeading {
                color: #ffffff;
                font-size: 22pt;
                font-weight: bold;
            }

            QLabel#PageDescription {
                color: #aaaaaa;
                font-size: 10pt;
            }

            QFrame#PageDivider {
                background-color: #303030;
                border: none;
            }

            QLabel#Placeholder {
                background-color: #101010;
                color: #777777;
                border: 1px solid #292929;
                border-radius: 8px;
                font-size: 12pt;
            }

            /* =
               MESH PAGE
               = */

            QLabel#MeshLabel {
                color: #ffffff;
                font-weight: bold;
                padding-top: 10px;
            }

            QLineEdit#MeshPathInput {
                background-color: #101010;
                color: #ffffff;
                border: 1px solid #404040;
                border-radius: 5px;
                padding: 10px;
                selection-background-color: #555555;
                min-height: 22px;
            }

            QPushButton#BrowseMeshButton {
                background-color: #ffffff;
                color: #000000;
                border: none;
                border-radius: 5px;
                padding: 10px 22px;
                font-weight: bold;
            }

            QPushButton#BrowseMeshButton:hover {
                background-color: #dcdcdc;
            }

            QPushButton#BrowseMeshButton:pressed {
                background-color: #aaaaaa;
            }

            QLabel#MeshStatus {
                color: #aaaaaa;
                padding-top: 5px;
            }
            
        /* =
        READ MESH BUTTON
        = */

        QPushButton#ReadMeshButton {
            background-color: #292929;
            color: #ffffff;
            border: 1px solid #505050;
            border-radius: 5px;
            padding: 10px 22px;
            font-weight: bold;
        }

        QPushButton#ReadMeshButton:hover {
            background-color: #3a3a3a;
        }

        QPushButton#ReadMeshButton:pressed {
            background-color: #505050;
        }

        QPushButton#ReadMeshButton:disabled {
            color: #777777;
            background-color: #1a1a1a;
        }

        /* =
        ZONE TABLE
        = */

        QTableWidget#ZoneTable {
            background-color: #101010;
            alternate-background-color: #181818;
            color: #ffffff;
            border: 1px solid #303030;
            border-radius: 5px;
            gridline-color: #303030;
            selection-background-color: #404040;
            selection-color: #ffffff;
        }

        QTableWidget#ZoneTable::item {
            padding: 8px;
        }

        QHeaderView::section {
            background-color: #222222;
            color: #ffffff;
            padding: 9px;
            border: none;
            border-bottom: 1px solid #404040;
            font-weight: bold;
        }


        /* =
        SOLVER SETTINGS CARDS
        = */

        QGroupBox#SettingsCard {
            color: #ffffff;
            background-color: #080808;
            border: 1px solid #303030;
            border-radius: 8px;
            margin-top: 12px;
            font-size: 10pt;
            font-weight: bold;
        }

        QGroupBox#SettingsCard::title {
            subcontrol-origin: margin;
            left: 14px;
            padding: 0 8px;
        }

        /* =
        SELECTABLE OPTION CARDS
        = */

        QPushButton#OptionCard {
            background-color: #111111;
            color: #bdbdbd;
            border: 1px solid #353535;
            border-radius: 7px;
            padding: 12px;
            font-size: 11pt;
            font-weight: normal;
        }

        QPushButton#OptionCard:hover {
            background-color: #1b1b1b;
            border: 1px solid #777777;
            color: #ffffff;
        }

        QPushButton#OptionCard:checked {
            background-color: #252525;
            color: #ffffff;
            border: 2px solid #ffffff;
            font-weight: bold;
        }

        /* =
        ENERGY / VISCOUS SETTINGS
        = */

        QFrame#EnergyContainer,
        QFrame#ViscousContainer {
            background-color: #101010;
            border: 1px solid #303030;
            border-radius: 7px;
        }

        QLabel#SettingTitle {
            color: #ffffff;
            font-size: 11pt;
            font-weight: bold;
        }

        QLabel#SettingDescription {
            color: #999999;
            font-size: 9pt;
        }

        QCheckBox#EnergyCheckBox {
            color: #ffffff;
            spacing: 8px;
            font-weight: bold;
        }

        QCheckBox#EnergyCheckBox::indicator {
            width: 19px;
            height: 19px;
        }

        QCheckBox#EnergyCheckBox::indicator:unchecked {
            background-color: #111111;
            border: 1px solid #555555;
            border-radius: 4px;
        }

        QCheckBox#EnergyCheckBox::indicator:checked {
            background-color: #0078D4;
            border: 1px solid #0078D4;
            border-radius: 4px;
        }

        QComboBox#SolverComboBox {
            background-color: #111111;
            color: #ffffff;
            border: 1px solid #404040;
            border-radius: 5px;
            padding: 8px 12px;
            font-size: 10pt;
        }

        QComboBox#SolverComboBox:hover {
            border: 1px solid #777777;
        }

        QComboBox#SolverComboBox QAbstractItemView {
            background-color: #111111;
            color: #ffffff;
            selection-background-color: #303030;
            selection-color: #ffffff;
            border: 1px solid #404040;
            outline: none;
        }

        
        QGroupBox#MaterialSubGroup {
            color: #ffffff;
            background-color: #101010;
            border: 1px solid #303030;
            border-radius: 6px;
            margin-top: 8px;
            padding: 0px;
            font-weight: bold;
        }

        QGroupBox#MaterialSubGroup::title {
            subcontrol-origin: margin;
            left: 12px;
            padding: 0 6px;
        }

        QLabel#MaterialName {
            color: #ffffff;
            font-size: 13pt;
            font-weight: bold;
            padding: 3px;
        }

        QFrame#InfoContainer {
            background-color: #191919;
            border: 1px solid #4a4a4a;
            border-radius: 5px;
        }

        QLabel#InfoIcon {
            background-color: #292929;
            color: #ffffff;
            border: 1px solid #777777;
            border-radius: 11px;
            font-weight: bold;
        }

        QLabel#InfoMessage {
            color: #dedede;
            font-size: 9pt;
        }

        QDoubleSpinBox#MaterialInput {
            background-color: #111111;
            color: #ffffff;
            border: 1px solid #404040;
            border-radius: 4px;
            padding: 6px;
            min-height: 24px;
        }

        QDoubleSpinBox#MaterialInput:focus {
            border: 1px solid #888888;
        }
        
        /* Boundary type dropdown */

        QComboBox#BoundaryTypeCombo {
            background-color: #111111;
            color: #ffffff;
            border: 1px solid #404040;
            border-radius: 4px;
            padding: 4px 8px;
            min-height: 25px;
        }

        QComboBox#BoundaryTypeCombo:hover {
            border: 1px solid #777777;
        }

        QComboBox#BoundaryTypeCombo QAbstractItemView {
            background-color: #111111;
            color: #ffffff;
            selection-background-color: #303030;
            selection-color: #ffffff;
            border: 1px solid #404040;
        }

        QTableWidget#ZoneTable {
            background-color: #101010;
            alternate-background-color: #181818;
            color: #eaeaea;
            gridline-color: #303030;
            border: 1px solid #303030;
            selection-background-color: #292929;
            selection-color: #ffffff;
        }

        QTableWidget#ZoneTable::item {
            padding: 5px;
        }

        QHeaderView::section {
            background-color: #202020;
            color: #ffffff;
            border: none;
            border-bottom: 1px solid #353535;
            padding: 7px;
            font-weight: bold;
        }

        /* FORCE ALL STANDARD INPUT CONTROLS TO DARK, INCLUDING UNNAMED CONTROLS */
        QLineEdit,
        QTextEdit,
        QPlainTextEdit,
        QComboBox,
        QSpinBox,
        QDoubleSpinBox,
        QAbstractSpinBox {
            background-color: #202020;
            color: #ffffff;
            border: 1px solid #454545;
            border-radius: 5px;
            selection-background-color: #454545;
            selection-color: #ffffff;
        }

        QComboBox {
            padding: 5px 8px;
            min-height: 22px;
        }

        QComboBox QAbstractItemView {
            background-color: #202020;
            color: #ffffff;
            selection-background-color: #454545;
            selection-color: #ffffff;
            border: 1px solid #454545;
        }

        QLineEdit:focus,
        QTextEdit:focus,
        QPlainTextEdit:focus,
        QComboBox:focus,
        QSpinBox:focus,
        QDoubleSpinBox:focus,
        QAbstractSpinBox:focus {
            border: 1px solid #777777;
        }

        """)
    
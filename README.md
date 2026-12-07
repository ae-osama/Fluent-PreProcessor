# Fluent Preprocessor

A Python-based preprocessing application for aerodynamic CFD simulations using ANSYS Fluent.

Fluent Preprocessor allows users to configure aerodynamic simulations and generate Fluent journal files without launching the Fluent graphical interface. It also includes a SLURM script generator for running simulations on HPC clusters.

## Features

- Configure aerodynamic simulation settings.
- Generate Fluent journal files.
- Configure solver settings and boundary conditions.
- Set up turbulence models and solution controls.
- Configure parametric studies.
- Generate SLURM scripts for HPC simulations.
- Prepare simulation cases without manually configuring Fluent through its GUI.

## Technologies

- Python
- PySide6
- ANSYS Fluent
- SLURM
- PyInstaller

## Installation

Clone the repository:

```bash
git clone YOUR_REPOSITORY_URL
cd Fluent-Preprocessor
```

Install dependencies:

```bash
pip install -r requirements.txt
```

## Running the Application

```bash
python src/main.py
```

## Building the Executable

The project includes PyInstaller specification files for packaging the application into a Windows executable.

## Requirements

- Python
- Required Python packages listed in `requirements.txt`
- ANSYS Fluent for executing generated simulation journals
- SLURM environment for HPC job submission

## License

License information will be added later.

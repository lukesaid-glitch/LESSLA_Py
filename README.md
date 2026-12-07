# LESSLA.Py
A single station analysis algorithm 


Introduction
This Python-based application detects, analyses, and localises local earthquakes using single-station seismic data. The software contains tools for data processing, automatic phase picking, azimuth estimation, magnitude calculation and distance calculation. It can generate earthquake reports that are easy to view in the GUI.
This installation manual describes how to download, install, configure, and open LESSLA.Py on your device. It also explains how to use the configuration files and provides example seismic data and pre-generated results supplied with the software.
The software was developed using PyCharm 2025.1.6.2, and this guide will follow the. Although this guide uses PyCharm, you can also open the project in other Python development environments, such as Spyder, as long as the required Python libraries are installed and the project files remain in their original directory structure.

Data acknowledgements
The Central Mediterranean bathymetric data used in LESSLA.Py are sourced from GEBCO’s global gridded bathymetric datasets. The coastline data are obtained from OpenStreetMap Data, available at https://osmdata.openstreetmap.de/data/coastlines.html. We gratefully acknowledge both sources for providing the geographical data used to generate the maps in LESSLA.Py.

Downloading the LESSLA.Py folder
All the Python scripts, configuration files, and supporting folders required to run LESSLA.Py are provided in the Google Drive folder named LESSLA. To download the code, you need to:
Open the Google Drive link provided with the project documentation.
Locate the folder named LESSLA.
Download the entire folder to your computer. If Google Drive downloads it as a ZIP folder, extract the archive before proceeding.
Important: Download the complete folder rather than individual Python files. LESSLA.Py relies on several scripts, configuration files, and supporting directories working together. The original folder structure must therefore be preserved, or else the code will not work properly. 

Opening the project in PyCharm
The following instructions use PyCharm 2025.1.6.2, but should be similar to other versions of PyCharm and Python readers. To open the code, you need to:
Open PyCharm/any Python reader. 
From the welcome screen, select Open. If a project is already open, use File -> Open.
Navigate to the location where the LESSLA folder was downloaded.
Select the LESSLA folder and open it as a project.
Allow PyCharm to load and index the project files.
Once the project has loaded, the Python scripts and supporting folders should appear in the Project panel.

Configuring the Python interpreter
LESSLA.Py requires a Python interpreter with the necessary libraries installed. If PyCharm asks you to configure a Python interpreter, create or select a virtual environment for the project. In PyCharm, open Settings ->Project -> Python Interpreter (This could vary depending on the PyCharm version or Python reader you are using). Select an existing compatible interpreter or create a new virtual environment. Ensure that the selected Python version is compatible with the dependencies listed in the next section.

Installing the required Python libraries
LESSLA.Py uses several Python libraries for processing. The following libraries must be installed in the Python environment selected for the project:
NumPy
Pandas
GeoPandas
Xarray
SciPy
OpenPyXL
Matplotlib
PySide6
ObsPy
Numba

Furthermore, the code also uses the standard Python libraries: 
os
sys
csv
subprocess
shutil
math
json
glob
argparse
datetime
traceback
pathlib, 

These do not require separate installation.

To install the libraries, you can either go to Settings and manually download each library in the interpreter or use the terminal associated with the project's selected Python environment. To download via the terminal, you need to:
Open the LESSLA.Py project in PyCharm.
Open the Terminal panel.
Ensure that the terminal is using the project's intended Python environment.
Run the following command to install the required libraries: 
   

python -m pip install numpy pandas geopandas xarray scipy openpyxl matplotlib PySide6 obspy numba
Wait for the installation to finish. Some packages may take longer to install because they have additional dependencies.


Configuration files
LESSLA.Py includes two JSON configuration files: station.json and trigger_parameters.json. These files let users easily change the station they are analysing and adjust the STA/LTA algorithm's sensitivity. 

Station configuration: station.json
The file station.json contains the configuration for the seismic data client and the stations used by LESSLA.Py. The default configuration uses the stations that make up the Malta Seismic Network, with the data client configured to use INGV. The file can be modified to use stations and data from other clients. 
Currently, there seems to be an issue accessing data from INGV; therefore, if you try to download data from this client, you might get an error. The software has also been tested with other data clients and stations, where data retrieval and processing have worked successfully. Furthermore, LESSLA first checks the archive folder for miniseed data. Only when it finds the archive folder empty does the code connect to the client to download the data. 

Trigger configuration: trigger_parameters.json
The file trigger_parameters.json contains the default parameters used by the STA/LTA trigger-detection procedure. These parameters determine the algorithm's sensitivity. You can adjust them according to the characteristics of the seismic station and the background noise recorded by its sensor.

Example data and pre-generated results
It is very important to keep the original archive and output folders intact when first setting up the project. 

Archive folder
For the stations listed in the configuration file, the archive folder contains a day of miniseed data. This data can be used for initial testing of LESSLA.Py. The data includes HHZ, HHN, and HHE for WDD, and XLND for 2026-10-23. 

Output folder
The output folder contains the output of the automatically generated result of a LESSLA.Py run for a particular day.  The example output of XLND 2026-10-23 is provided for reference. 

Running LESSLA.Py
Once the folder has been downloaded and the libraries have been installed, LESSLA.Py should be ready to use.
Open the LESSLA project in PyCharm.
Locate the script GUI.py
Press the RUN button. 
Wait for the graphical user interface to open.
And just like that, the GUI of LESSLA.Py should open. From there, you can analyse the data, manually verify it, download it, filter it, etc. 


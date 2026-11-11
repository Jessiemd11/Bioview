# Bioview

Bioview setup for NCS

A modified version of `bioview` 0.9.2 from PyPI (by Aakash Kapoor, GPL-v3), used for MIMO measurements with the Ettus USRP B210.
This repo can be installed directly with `pip` and includes an example launcher, `launch_bioview.py`.

## Differences from upstream 0.9.2

- **Triangle-wave calibration (calibration probe)**: a gated triangle-wave AM probe signal is injected at the start and at the end of each recording (2 kHz × 5 cycles, once every 1 s, alternating between the two Tx channels).
  It is used to assess each channel's quality and to compute the CVI / LUT. Results are saved to `<file name>_calibration.json`, and a start / end comparison window pops up when the recording ends.
  - The analyzer automatically finds where the bursts are in the whole stream (the delay caused by Rx buffering differs every time), so no manual alignment is needed.
  - Each period starts with 100 ms of unmodulated carrier, so every burst has a stable carrier reference before it.
  - The window shows the burst with the highest correlation coefficient for each channel. A curve that goes out of range is automatically rescaled and noted in the title, and a channel with no usable burst is clearly marked.
  - Two more files are saved next to the JSON, with the same name (and `_N` suffix):
    - `<file name>_calibration.h5`: the start and end calibration signals (datasets `start` and `end`, each `(num_channels, n, 2)`) at the calibration rate (`samp_rate / cal_ds`, 50 kHz by default), before they are downsampled to the saved rate. The two components are I/Q or amplitude/phase, the same as the main `.h5`. Rates and settings are in the JSON.
    - `<file name>_calibration_probe.png`: a screenshot of the start / end comparison window. It may not be saved if the app is closed while a calibrated recording is still running.
- **Annotation**: the text file (`.log`) is only created on the **first annotation**; a recording with no annotations leaves no `.log`.
  The file name follows the recording's `.h5` name (e.g. `example_2.h5` → `example_2.log`).
  Time 0 is the first sample of the `.h5`. Key presses and the Mark Event button use the press time recorded by the OS (unaffected by GUI lag); voice prompts use the time playback started.

## Installing on a new computer (Windows 10/11)

1. **Python 3.12 x64**
   Download the 3.12 x64 installer from [python.org](https://www.python.org/downloads/windows/) and check *Add python.exe to PATH* (keep `pip` and `venv` selected).
   This package requires Python `>=3.12,<3.13`; **3.13 will not work**. After installing, check in a command prompt: `python --version`
2. **UHD 4.8.0.0**
   Download the Windows installer for `uhd_4.8.0.0-release` from <https://files.ettus.com/binaries/> and install it (selecting the drivers and the FPGA images downloader is recommended).
   After installing, **reopen** your command prompt or PowerShell.

   > ⚠️ This repo's `pyproject.toml` **pins** the Python `uhd` package **to 4.8.0.0** to match the driver version installed here.
   > If you install a different UHD driver version (e.g. 4.11.0.0), remember to change the `uhd` version in `pyproject.toml` to match and
   > `pip install` again; otherwise you will get a warning that the `uhd.dll` and Python API versions don't match (see FAQ below).
3. **USB driver (B200 / B210)**
   Connect the B210 (to a USB 3.0 port), then use [Zadig](https://zadig.akeo.ie/) to select the B200/B210 device and install the **WinUSB** driver.
4. **FPGA images and device test**
   If you didn't select FPGA images when installing UHD, run `uhd_images_downloader` (or rerun the installer and select it). Then test:
   ```bat
   uhd_find_devices
   uhd_usrp_probe
   ```
   `uhd_find_devices` should list the B210.
5. **Create a virtual environment**
   ```bat
   python -m venv bioview_env
   bioview_env\Scripts\activate
   ```
6. **Install BioView (this repo's modified version)**
   ```bat
   pip install git+https://github.com/Jessiemd11/Bioview.git
   ```
   This automatically installs numpy (<2), PyQt6, pyqtgraph, scipy, h5py, matplotlib, qtawesome, pygame, darkdetect and the Python `uhd` package.
   If the code is on another branch, append `@branch-name` to the URL.

   > A plain `pip install bioview` only installs the **unmodified** version from PyPI (without the calibration feature or the annotation changes above).
7. **Verify the installation**
   ```bat
   python -c "import uhd, bioview; print('ok')"
   ```
8. **Run**
   Get `launch_bioview.py` (`git clone` this repo, or download just that file), adjust the parameters as needed, then:
   ```bat
   bioview_env\Scripts\activate
   python launch_bioview.py
   ```
   - `save_dir`: defaults to the user's `Downloads` folder; can be changed to another path.
   - `if_freq`, `rx_gain`, `tx_gain`, `samp_rate`, etc. are USRP parameters; adjust them for your experiment.
   - The program writes `crash.log` (faulthandler) to the current folder.

### FAQ

- `import uhd` fails: make sure UHD 4.8.0.0 is installed and **restart your terminal**; the virtual environment must have the `uhd` package (`pip show uhd`).
- `uhd_find_devices` finds the device, but Bioview never connects: `device_name` (e.g. `'MyB210'`) is only a display label;
  what is actually used to search for the device is `device_args` (only on the first connection, before the serial number is cached). If `device_args` is not a valid
  UHD query string (e.g. it is not empty and doesn't start with `type=`/`serial=`/`addr=`), the device can't be found and the connection fails.
  For a single B210, set `device_args = 'type=b200'`; if several USRPs are connected, use the serial number from the
  `_____MBOARD serial` field in the `uhd_usrp_probe` output and set `device_args = 'serial=XXXXXXXX'`.
  After the first successful connection, the serial number is written to `%USERPROFILE%\.bioview\serial_maps` (keyed by `device_name`);
  later connections use the cached serial number directly and no longer use `device_args`. If the serial cache is wrong (e.g. you switched devices but kept the same
  `device_name`), delete that file so the program searches again.
- `WARNING: Version conflict between uhd.dll(...) and the Python API build version(...)` appears: the UHD driver installed on the system and the Python `uhd` package in the virtual environment are different versions (e.g. pip installed a newer version than the driver).
  Run `pip install uhd==<driver version>` in the virtual environment (e.g. `pip install uhd==4.8.0.0`) so the versions match; `pyproject.toml` already pins `uhd` to 4.8.0.0, so a normal install shouldn't hit this.
- `THESE PACKAGES DO NOT MATCH THE HASHES ...` appears during `pip install`: this is usually caused by an unstable network (campus network / VPN / antivirus interception) or a corrupted local pip cache, not by tampered packages.
  Clear the cache and reinstall: `pip cache purge`, then `pip install --no-cache-dir git+https://github.com/Jessiemd11/Bioview.git`. Only if the same package keeps failing with the same hash should you suspect the network environment (e.g. SSL interception by a corporate proxy).
- B210 not detected: rerun Zadig to install WinUSB, try another USB 3.0 port/cable, then run `uhd_find_devices` again.
- Old batch files (e.g. `launch bioview.bat`) contain hard-coded absolute paths; when moving to a new computer, change them to the virtual environment and script paths on that computer.
- BIOPAC integration requires obtaining the BIOPAC Hardware API yourself; it is not included in this repo.
- `Tx underflows` / `Tx restarted` / `Rx dropped ... samples` / `Save pipeline is X s behind` appears in the log: the computer can't keep up with the B210's data stream (Tx drops out or Rx loses samples).
  The program realigns the phase automatically after a gap, but a short blank is still left. When recording: plug the laptop into power, choose the "High performance" power plan,
  disable USB selective suspend and sleep, plug the B210 directly into a USB 3.0 port, avoid switching to other resource-heavy programs while recording (video, cloud sync, large copies), and don't adjust gains during a recording.
  At startup the program automatically turns off Windows power throttling (EcoQoS) for Bioview and sets its priority to "High"; the result is shown in the log.
- Whenever a recording is opened with saving on, the log is also saved to `<file name>_log.txt` in the same folder as the `.h5`.

## License

GPL-v3, see [LICENSE](LICENSE). The original copyright belongs to the upstream BioView author, Aakash Kapoor; this repo is a modified version of it.

import uhd

from PyQt6.QtCore import QThread, pyqtSignal

from bioview.utils import setup_ref, setup_pps, check_channels, get_usrp_address, update_usrp_address
from bioview.constants import TX_NUM_SEND_FRAMES

class Controller(QThread):
    initSucceeded = pyqtSignal(uhd.usrp.MultiUSRP, object, object)
    initFailed = pyqtSignal(str)
    logEvent = pyqtSignal(str, str)
    
    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config = config
        self.usrp = None
    
    def run(self):
        # Performs device discovery and initialization in its own separate thread.
        try:
            ser = get_usrp_address(self.config.device_name)
            found = uhd.find(f'serial={ser}') if ser is not None else []
            if found:
                addr = found[0]
            else:
                if ser is not None:
                    # The cached device was swapped out / unplugged - look
                    # for whatever matches device_args and re-cache it
                    self.logEvent.emit('warning', f'Cached USRP serial {ser} not found - searching with device_args')
                found = uhd.find(self.config.device_args)
                if not found:
                    raise RuntimeError(
                        f"No USRP device found for device_args='{self.config.device_args}'. "
                        f"Check `uhd_find_devices`/`uhd_usrp_probe` and, if you have more than "
                        f"one USRP, set device_args to e.g. 'serial=XXXXXXXX'."
                    )
                addr = found[0]
                ser = addr['serial']
                # Store it for future use
                update_usrp_address(self.config.device_name, ser)
            
            # Deep host buffers both ways (~1 s Rx, ~0.26 s Tx at 2 ch x 1 MS/s):
            # the default 16 Tx frames left only ~16 ms of slack -> underflows
            self.usrp = uhd.usrp.MultiUSRP(f'serial={ser},num_recv_frames=1024,num_send_frames={TX_NUM_SEND_FRAMES}')
            
            # Always select the subdevice first, the channel mapping affects the other settings
            self.usrp.set_rx_subdev_spec(uhd.usrp.SubdevSpec(self.config.rx_subdev))
            self.usrp.set_tx_subdev_spec(uhd.usrp.SubdevSpec(self.config.tx_subdev))
            
            # Set the reference clock - Return on failure
            if not setup_ref(
                self.usrp, 
                self.config.clock, 
                self.usrp.get_num_mboards()
            ):
                self.initFailed.emit('Unable to lock reference clock')
                return
            self.logEvent.emit('debug', 'Reference Locked')
            
            # Set the PPS source - Return on failure
            if not setup_pps(
                self.usrp, 
                self.config.pps, 
                self.usrp.get_num_mboards()
            ):
                self.initFailed.emit('Unable to lock timing source')
                return 
            self.logEvent.emit('debug', 'Timing Source Locked')
            
            # At this point, we can assume our device has valid and locked clock and PPS
            rx_channels, tx_channels = check_channels(
                self.usrp, 
                self.config.rx_channels, 
                self.config.tx_channels
            )
            if not rx_channels and not tx_channels:
                # If the check returned two empty channel lists, that means something went wrong
                self.initFailed.emit('Mismatch between channel configuration specified and actual channels available on device')
                return
                
            self.logEvent.emit('debug', 'Channels Validated')    
            
            samp_rate = self.config.samp_rate
            carrier_freq = self.config.carrier_freq
            
            # Setup Rx channels
            rx_gain = self.config.rx_gain
            for idx, chan in enumerate(rx_channels):
                self.usrp.set_rx_rate(samp_rate, chan)
                self.usrp.set_rx_freq(carrier_freq, chan)
                self.usrp.set_rx_gain(rx_gain[idx], chan)
                self.usrp.set_rx_antenna('RX2', chan)
            self.logEvent.emit('debug', 'Rx Channels Configured')
            
            # Setup Tx channels
            tx_gain = self.config.tx_gain
            for idx, chan in enumerate(tx_channels):
                self.usrp.set_tx_rate(samp_rate, chan)
                self.usrp.set_tx_freq(carrier_freq, chan)
                self.usrp.set_tx_gain(tx_gain[idx], chan)
                self.usrp.set_tx_antenna('TX1', chan)
            self.logEvent.emit('debug', 'Tx Channels Configured')                
                
            # Setup streamer objects 
            stream_args = uhd.usrp.StreamArgs(
                self.config.cpu_format, 
                self.config.get_param_value('wire_format')
            )
            
            stream_args.channels = tx_channels
            self.tx_streamer = self.usrp.get_tx_stream(stream_args)
            
            stream_args.channels = rx_channels
            self.rx_streamer = self.usrp.get_rx_stream(stream_args)
            
            self.logEvent.emit('debug', f'Connected to USRP: {addr}')
            # Emit success
            self.initSucceeded.emit(self.usrp, self.tx_streamer, self.rx_streamer)
        except Exception as e: 
            self.initFailed.emit(f'Unable to initialize device: {e}')
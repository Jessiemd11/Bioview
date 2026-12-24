CLOCK_TIMEOUT = 1000  # 1000ms timeout for external clock locking
INIT_DELAY = 0.05  # 50mS initial delay before transmit
SETTLING_TIME = 0.3
FILLING_TIME = 0.35

SAVE_BUFFER_SIZE = 100

# Host-side Tx transport frames (UHD 'num_send_frames' device arg). UHD's B200
# default of 16 is only ~16 ms of samples at 2 ch x 1 MS/s: the Tx thread then
# has to be back in send() within ~16 ms every time or the device underflows.
# 256 frames is ~0.26 s of slack. Samples queued here are still to be played
# when send() returns, so any timed (re)start must lie beyond them - see
# TransmitWorker / wait_burst_ack().
TX_NUM_SEND_FRAMES = 256

# recv() timeout once the Rx stream is flowing. The Rx host buffer
# (num_recv_frames=1024) holds ~1 s, so a longer wait costs nothing, and a
# timeout then means a real stall rather than e.g. the brief stop/flush/restart
# UHD does on a 2-channel B210 after an overflow.
RX_RECV_TIMEOUT_S = 0.25

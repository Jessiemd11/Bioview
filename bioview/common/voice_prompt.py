import time
import pygame

# Shares pygame.mixer.music with the legacy InstructionsWorker audio mode
# (instructions.py) - use only one of the two for audio in a given recording.

# Path loaded by prepare_voice_prompt() and not yet played - lets the next
# play_voice_prompt() of the same file skip the (slow) mixer init + load
_prepared_path = None

def _ensure_mixer():
    if not pygame.mixer.get_init():
        pygame.mixer.init()

def prepare_voice_prompt(path):
    ''' Open the audio device and load `path` ahead of time, so that the
    later play_voice_prompt() during the recording is only music.play().
    Opening the device / loading the file can block the calling thread (and
    the GIL) for hundreds of ms - enough to overflow the USRP Rx stream if
    done mid-recording. Raises on a missing/unreadable file. '''
    global _prepared_path
    _prepared_path = None
    _ensure_mixer()
    pygame.mixer.music.load(str(path))
    _prepared_path = str(path)

def play_voice_prompt(path):
    ''' Start playing `path` once. Returns immediately (music.play() streams
    in the background) with the time.monotonic() playback started at, raises
    on a missing/unreadable file. '''
    global _prepared_path
    if _prepared_path is None or _prepared_path != str(path):
        _ensure_mixer()
        pygame.mixer.music.load(str(path))
    # Single use: anything else may load into pygame.mixer.music afterwards
    _prepared_path = None
    # Taken after mixer init and file load, which can take a while
    onset = time.monotonic()
    pygame.mixer.music.play()
    return onset

def stop_voice_prompt():
    global _prepared_path
    _prepared_path = None
    try:
        if pygame.mixer.get_init():
            pygame.mixer.music.stop()
    except pygame.error:
        pass

def is_voice_prompt_playing():
    try:
        return bool(pygame.mixer.get_init()) and pygame.mixer.music.get_busy()
    except pygame.error:
        return False

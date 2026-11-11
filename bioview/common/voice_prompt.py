import time
import pygame

# Shares pygame.mixer.music with the legacy InstructionsWorker audio mode
# (instructions.py) - use only one of the two for audio in a given recording.

def _ensure_mixer():
    if not pygame.mixer.get_init():
        pygame.mixer.init()

def play_voice_prompt(path):
    ''' Start playing `path` once. Returns immediately (music.play() streams
    in the background) with the time.monotonic() playback started at, raises
    on a missing/unreadable file. '''
    _ensure_mixer()
    pygame.mixer.music.load(str(path))
    # Taken after mixer init and file load, which can take a while
    onset = time.monotonic()
    pygame.mixer.music.play()
    return onset

def stop_voice_prompt():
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

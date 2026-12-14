import sys
import detection_engine
import serial

def test_installation():
    assert sys.prefix != sys.base_prefix
    assert serial.VERSION == "3.5"
    assert detection_engine.__file__

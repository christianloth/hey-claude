"""Quick test to verify the USB microphone is working before launching the daemon."""
import pyaudio
import struct
import math

def rms(data):
    count = len(data) // 2
    shorts = struct.unpack(f"{count}h", data)
    return math.sqrt(sum(s**2 for s in shorts) / count)

pa = pyaudio.PyAudio()

# List all input devices so user can identify their USB mic
print("Available input devices:")
for i in range(pa.get_device_count()):
    info = pa.get_device_info_by_index(i)
    if info["maxInputChannels"] > 0:
        print(f"  [{i}] {info['name']}")

print()
stream = pa.open(format=pyaudio.paInt16, channels=1, rate=16000,
                 input=True, frames_per_buffer=512)

print("Recording 3 seconds... speak into your USB microphone")
levels = []
for _ in range(3 * 16000 // 512):
    data = stream.read(512)
    levels.append(rms(data))

stream.stop_stream()
stream.close()
pa.terminate()

avg = sum(levels) / len(levels)
peak = max(levels)
print(f"Average RMS: {avg:.1f}  |  Peak RMS: {peak:.1f}")
if avg > 50:
    print("Microphone is working")
else:
    print("Microphone level very low -- check System Settings > Sound > Input")
    print("  Make sure your USB mic is selected as the input device")

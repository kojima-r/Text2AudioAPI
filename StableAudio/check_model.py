import torch
import soundfile as sf
from diffusers import StableAudioPipeline

pipe = StableAudioPipeline.from_pretrained("stabilityai/stable-audio-open-1.0", torch_dtype=torch.float16)
print(pipe)
print("=== pipe.vae ==")
print(pipe.vae)
print("=== pipe.transformer ==")
print(pipe.transformer)

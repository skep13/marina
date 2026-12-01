# Running her brain on a server

The bridge runs headless on Linux, which is how the Telegram side stays up
while the Mac sleeps.

## Example: llama.cpp on an iGPU

A Proxmox container with llama.cpp built for Vulkan can serve Qwen3.6
35B-A3B on a Ryzen 7 255's Radeon 780M. It's a mixture of experts with only
3B parameters active per token, so it holds a conversation at a decent pace
without a graphics card.

```bash
cmake -B build -DGGML_VULKAN=ON && cmake --build build -j --target llama-server
llama-server -m Qwen3.6-35B-A3B-UD-Q4_K_M.gguf --alias marina -ngl 999 -c 65536 -np 2 -fa on --jinja
```

The 780M only gets the RAM the kernel lets it map. Raise that with
`amdgpu.gttsize=20480 ttm.pages_limit=5242880` on the kernel command line.

## The headless bridge

- Install `libportaudio2` and `libsndfile1`, then
  `server/requirements-mac.txt`.
- Set `MARINA_ROOT` to the code and `MARINA_DATA` to a writable folder for
  her config and memory.

## The AI box

[`appliance/`](../../appliance/) turns a mini PC into a portable AI box. Plug
a device into it, or join its Wi-Fi, and Marina is at `http://ai.local`: her
app over HTTPS for phones, Open WebUI and the model API, all with no setup on
the device. It can host its own Wi-Fi while joining another network, take an
address from whatever it's plugged into, and be reached over Tailscale.

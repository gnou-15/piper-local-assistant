# Workspace Handbook

## Who I Am

- Name: Daniel
- OS: Windows 11 Pro (PowerShell terminal)
- Local AI Hardware: NVIDIA RTX 3050 (8 GB VRAM) + 16 GB RAM
- Local AI Stack: Ollama (`qwen3:8b-q4_K_M` on GPU) + Piper TTS (`en_GB-cori-medium` on CPU)

## Coding & Workflow Rules

- Always explain _why_ a change is being made in plain, beginner-friendly terms before editing code.
- Prefer built-in Python libraries when possible before suggesting `pip install`.
- Never delete or overwrite `ping_notify.py` or the `.onnx` voice files without explicit approval.
- Keep code modular: one clear job per script.

## Delegation & Verification

- For multi-step tasks, outline a short numbered plan before modifying files.
- Always end code-editing responses with a copy-pasteable `powershell` git block targeting `main`.
- Always end your response with a one-line status check: `[Status: Ready for next step]`.

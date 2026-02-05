# Mini MMO (ASCII Proof of Concept)

This project is a **small multiplayer game proof of concept** built around a
server-authoritative model, ASCII rendering, and content-driven design.

The goal is **not** to build a large MMO, but to explore how far you can get with:
- a small world
- simple rules
- strong tooling (editors)
- clear and readable architecture

The focus is on *fun, clarity, and iteration speed*, not scale.

---

## Core Ideas

- Server-authoritative gameplay
- ASCII-based client (terminal / curses)
- Minimal world, built by humans
- Simple but meaningful actions
- Quests as content, not code
- Tools that are fast or not worth having

---

## Features

- Multiplayer server with authoritative state
- Terminal-based ASCII client
- Delta-based state synchronization
- Player movement and interaction
- Resource gathering (trees, stone, crops)
- Building (bridges, chests)
- Inventory system
- Simple quest system (requirements + rewards)
- Chat between players

---

## Editors

The project includes **separate tools** for content creation:

- **World Editor**
  - Place terrain, NPCs, and quest givers
  - Hotbar-based, keyboard-only workflow
  - Designed for speed and iteration

- **Quest Editor**
  - Define quests (text, requirements, rewards)
  - Create NPCs and link quests to them
  - Produces valid JSON only

Editors are standalone programs and do not require the server to be running.

---

## Project Status

This project is a **proof of concept**.

- The engine is considered **v1 and mostly frozen**
- Focus is now on:
  - content
  - quests
  - world design
  - balance
- Restarting the server resets the world
- Long-term persistence is intentionally limited

---

## Requirements

- Python 3.10 or newer
- A Unix-like terminal (Linux / macOS recommended)
- Windows may work, but is not the primary target

---

## Running the Game

Start the server:

    python server.py

Start one or more clients:

    python client.py

Follow the prompts to log in or create a character.

---

## Philosophy

- Small systems beat big systems
- Content beats engine complexity
- Readability beats cleverness
- Tools should be faster than manual editing
- If something feels hard to express, the system is wrong

This project is about **finding the smallest possible MMO that is still fun**.
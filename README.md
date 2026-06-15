# QPuzzles

A premium, feature-rich offline Chess Puzzle Trainer and Solver built with Python, PyQt5, and SQLite.

`QPuzzles` allows you to load and practice millions of puzzles from the official Lichess puzzle database completely offline, track your performance, analyze positions with any UCI-compatible chess engine (e.g., Stockfish), and study specific themes or rating ranges.

---

## 🌟 Features

- **Offline Puzzle Database**: Built-in support for the Lichess puzzle dataset containing millions of puzzles.
- **Advanced Filtering**: Filter puzzles by specific themes (e.g., mates, tactics, opening, endgame) and target rating range.
- **Engine Analysis**: Integrated UCI engine support (`engine.py`) offering depth, score (centipawns/mate), and principal variation (PV) displays.
- **Detailed User Statistics**: Local SQLite tracking (`user_data.db`) of your rating, streak, solved/failed ratios, and session history.
- **Premium Dark UI**: Styled with a customized dark stylesheet (`styles.qss`) built for focus and comfort during long training sessions.
- **Custom Chessboard Component**: Powered by the modular [`gchessboard`](https://github.com/alexanderortizcuellar/gchessboard) submodule for a clean and interactive board GUI.

---

## 🛠️ Installation & Setup

### 1. Clone the Repository
Clone the repository recursively to fetch the `gchessboard` submodule:
```bash
git clone --recursive https://github.com/Alexanderortizcuellar/qpuzzles.git
cd qpuzzles
```

If you already cloned without submodules, initialize them:
```bash
git submodule update --init --recursive
```

### 2. Install Dependencies
Make sure you have Python 3.8+ installed. Install the required libraries:
```bash
pip install -r requirements.txt
```

### 3. Load the Puzzle Database
This application is designed to query chess puzzles from a local SQLite database named `lichess_puzzles.db`. 
- Ensure you have the database file in the root folder. 
- The database is listed in `.gitignore` to avoid pushing large binaries to GitHub.

---

## 🚀 How to Run

Launch the application using:
```bash
python puzzle_app.py
```

---

## 📁 Project Structure

```
qpuzzles/
│
├── gchessboard/          # Git Submodule - Interactive chessboard PyQt widget
│   └── ...
├── engine.py             # Qt process manager for UCI Chess Engines
├── puzzle_app.py         # Main PyQt5 application, UI layouts, and SQLite logic
├── styles.qss            # Custom stylesheet for the dark theme
├── requirements.txt      # Python package requirements
├── .gitignore            # Excludes databases and build artifacts
└── README.md             # Project documentation
```

---

## 🤝 Contributing

Contributions, bug reports, and suggestions are welcome! Feel free to open issues or submit pull requests.

---

## 📄 License

This project is open-source. Please refer to individual source files or licenses of included libraries for terms of use.

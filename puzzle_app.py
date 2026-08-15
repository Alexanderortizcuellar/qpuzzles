import sys
import os
import sqlite3
import random
import json
import io
import time
import datetime
import chess
import chess.pgn
from PyQt5.QtWidgets import (
    QApplication,
    QMainWindow,
    QStyle,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QComboBox,
    QSpinBox,
    QPlainTextEdit,
    QListWidget,
    QTabWidget,
    QListWidgetItem,
    QGroupBox,
    QCheckBox,
    QSplitter,
    QDialog,
    QTableWidget,
    QTableWidgetItem,
    QAbstractItemView,
    QHeaderView,
    QFrame,
    QMenu,
    QAction,
    QFileDialog,
)
from PyQt5.QtCore import Qt, QTimer, pyqtSignal, QUrl
from PyQt5.QtGui import QFont, QColor, QDesktopServices, QBrush, QIcon

# Insert gchessboard directory into Python path so relative imports work
sys.path.insert(
    0, os.path.abspath(os.path.join(os.path.dirname(__file__), "gchessboard"))
)
from gchessboard.src.board import BoardView
from gchessboard.src.promotion import PromotionDialog


class PuzzleDatabase:
    """
    Interface for the lichess_puzzles.db sqlite database.
    Handles theme loading, index creation, fast random queries, and user stats/runs storage.
    """

    def __init__(self, db_path="data/lichess_puzzles.db", user_db_path="data/user_data.db"):
        self.db_path = db_path
        self.user_db_path = user_db_path
        
        # Ensure directories exist
        for path in (self.db_path, self.user_db_path):
            dir_name = os.path.dirname(path)
            if dir_name and not os.path.exists(dir_name):
                os.makedirs(dir_name, exist_ok=True)
                
        self.conn = None
        self.user_conn = sqlite3.connect(self.user_db_path)
        self.db_loaded = False
        
        # Create user tables in user_data.db
        self.create_user_tables()
        
        # Attempt to load the lichess puzzles database
        if os.path.exists(self.db_path):
            self.load_lichess_db(self.db_path)

    def is_db_valid(self):
        if not self.conn:
            return False
        try:
            cur = self.conn.cursor()
            # check if puzzles and themes tables exist
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='puzzles';")
            if not cur.fetchone():
                return False
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='themes';")
            if not cur.fetchone():
                return False
            return True
        except Exception:
            return False

    def load_lichess_db(self, db_path):
        # Close old conn if open
        if self.conn:
            try:
                self.conn.close()
            except Exception:
                pass
        self.db_path = db_path
        self.db_loaded = False
        try:
            self.conn = sqlite3.connect(self.db_path)
            if self.is_db_valid():
                self.create_indices()
                self.db_loaded = True
                return True
            else:
                self.conn.close()
                self.conn = None
                return False
        except Exception as e:
            print(f"Error opening Lichess puzzles database: {e}")
            self.conn = None
            return False

    def create_indices(self):
        if not self.conn:
            return
        try:
            cur = self.conn.cursor()
            cur.execute("CREATE INDEX IF NOT EXISTS idx_puzzles_rating ON puzzles(Rating);")
            self.conn.commit()
        except Exception as e:
            print(f"Error creating indices: {e}")

    def create_user_tables(self):
        cur = self.user_conn.cursor()
        cur.execute("""
            CREATE TABLE IF NOT EXISTS user_stats (
                key TEXT PRIMARY KEY,
                solved_count INTEGER,
                failed_count INTEGER,
                user_rating INTEGER,
                streak INTEGER
            );
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS user_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT,
                time_limit TEXT,
                solved INTEGER,
                mistakes INTEGER,
                puzzles_json TEXT
            );
        """)
        self.user_conn.commit()

    def load_stats_db(self):
        cur = self.user_conn.cursor()
        cur.execute(
            "SELECT solved_count, failed_count, user_rating, streak FROM user_stats WHERE key = 'stats';"
        )
        row = cur.fetchone()
        if row:
            return row
        else:
            cur.execute(
                "INSERT INTO user_stats (key, solved_count, failed_count, user_rating, streak) VALUES ('stats', 0, 0, 1500, 0);"
            )
            self.user_conn.commit()
            return (0, 0, 1500, 0)

    def save_stats_db(self, solved_count, failed_count, user_rating, streak):
        cur = self.user_conn.cursor()
        cur.execute(
            "UPDATE user_stats SET solved_count = ?, failed_count = ?, user_rating = ?, streak = ? WHERE key = 'stats';",
            (solved_count, failed_count, user_rating, streak),
        )
        self.user_conn.commit()

    def save_run_db(self, date_str, time_limit, solved, mistakes, puzzles_list):
        cur = self.user_conn.cursor()
        puzzles_json = json.dumps(puzzles_list)
        cur.execute(
            "INSERT INTO user_runs (date, time_limit, solved, mistakes, puzzles_json) VALUES (?, ?, ?, ?, ?);",
            (date_str, time_limit, solved, mistakes, puzzles_json),
        )
        self.user_conn.commit()

    def load_runs_db(self):
        cur = self.user_conn.cursor()
        cur.execute(
            "SELECT date, time_limit, solved, mistakes, puzzles_json FROM user_runs ORDER BY id ASC;"
        )
        runs = []
        for row in cur.fetchall():
            runs.append(
                {
                    "date": row[0],
                    "time_limit": row[1],
                    "solved": row[2],
                    "mistakes": row[3],
                    "puzzles": json.loads(row[4]),
                }
            )
        return runs

    def clear_runs_db(self):
        cur = self.user_conn.cursor()
        cur.execute("DELETE FROM user_runs;")
        self.user_conn.commit()

    def get_themes(self):
        if not self.db_loaded or not self.conn:
            return []
        try:
            cur = self.conn.cursor()
            cur.execute("SELECT theme FROM themes ORDER BY theme ASC;")
            return [row[0] for row in cur.fetchall()]
        except Exception:
            return []

    def get_theme_id(self, theme_name):
        if not self.db_loaded or not self.conn:
            return None
        try:
            cur = self.conn.cursor()
            cur.execute("SELECT id FROM themes WHERE theme = ?;", (theme_name,))
            row = cur.fetchone()
            return row[0] if row else None
        except Exception:
            return None

    def get_theme_names(self, theme_ids):
        if not self.db_loaded or not self.conn or not theme_ids:
            return []
        try:
            cur = self.conn.cursor()
            placeholders = ",".join("?" for _ in theme_ids)
            cur.execute(
                f"SELECT theme FROM themes WHERE id IN ({placeholders});", theme_ids
            )
            return [row[0] for row in cur.fetchall()]
        except Exception:
            return []

    def fetch_random_puzzle(self, min_rating, max_rating, theme_name=None):
        if not self.db_loaded or not self.conn:
            return None
        try:
            cur = self.conn.cursor()
            if not theme_name or theme_name == "Any Theme":
                # Check how many puzzles exist in this range
                cur.execute(
                    "SELECT COUNT(*) FROM puzzles WHERE Rating BETWEEN ? AND ?;",
                    (min_rating, max_rating),
                )
                count = cur.fetchone()[0]
                if count == 0:
                    return None
                offset = random.randint(0, count - 1)
                cur.execute(
                    "SELECT PuzzleId, FEN, Moves, Rating, Themes FROM puzzles WHERE Rating BETWEEN ? AND ? LIMIT 1 OFFSET ?;",
                    (min_rating, max_rating, offset),
                )
                return cur.fetchone()
            else:
                theme_id = self.get_theme_id(theme_name)
                if not theme_id:
                    return None

                # SQL LIKE space-concatenation pattern to match space-separated list of IDs
                like_pattern = f"% {theme_id} %"
                cur.execute(
                    "SELECT COUNT(*) FROM puzzles WHERE Rating BETWEEN ? AND ? AND (' ' || Themes || ' ') LIKE ?;",
                    (min_rating, max_rating, like_pattern),
                )
                count = cur.fetchone()[0]
                if count == 0:
                    return None

                offset = random.randint(0, count - 1)
                cur.execute(
                    "SELECT PuzzleId, FEN, Moves, Rating, Themes FROM puzzles WHERE Rating BETWEEN ? AND ? AND (' ' || Themes || ' ') LIKE ? LIMIT 1 OFFSET ?;",
                    (min_rating, max_rating, like_pattern, offset),
                )
                return cur.fetchone()
        except Exception:
            return None

    def close(self):
        if self.conn:
            try:
                self.conn.close()
            except Exception:
                pass
        if self.user_conn:
            try:
                self.user_conn.close()
            except Exception:
                pass


class CenteredTableWidgetItem(QTableWidgetItem):
    def __init__(self, text):
        super().__init__(text)
        self.setTextAlignment(Qt.AlignCenter)


class ResultTableWidgetItem(CenteredTableWidgetItem):
    def __init__(self, text, is_solved):
        super().__init__(text)
        self.is_solved = is_solved
        self.setFont(QFont("Segoe UI", 10, QFont.Bold))

    def data(self, role):
        if role == Qt.ForegroundRole:
            if self.isSelected():
                return QBrush(QColor("#161512"))
            return QBrush(QColor("#2ecc71") if self.is_solved else QColor("#e74c3c"))
        return super().data(role)


class RunReviewDialog(QDialog):
    """
    Dialog to display the detailed results of a timed run.
    Allows clicking a puzzle to review it.
    """

    reviewPuzzle = pyqtSignal(dict)  # Emits the puzzle dict to review

    def __init__(self, run_record, parent=None):
        super().__init__(parent)
        self.parent = parent
        self.run_record = run_record
        self.setWindowTitle(f"Run Review - {run_record.get('date')}")
        self.resize(550, 450)
        self.setup_ui()
        self.apply_theme()

    def apply_theme(self):
        qss_path = os.path.join(os.path.dirname(__file__), "resources", "styles.qss")
        if os.path.exists(qss_path):
            try:
                with open(qss_path, "r") as f:
                    self.setStyleSheet(f.read())
            except Exception as e:
                print(f"Error styling dialog: {e}")

    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        # Title banner
        title_lbl = QLabel("RUN REVIEW DETAILS")
        title_lbl.setObjectName("summary_title")
        title_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(title_lbl)

        # Summary Card (Rounded and distinct background)
        card = QFrame()
        card.setObjectName("summary_card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(15, 12, 15, 12)
        card_layout.setSpacing(6)

        date_lbl = QLabel(f"<b>Date:</b> {self.run_record.get('date')}")
        limit_lbl = QLabel(f"<b>Time Limit:</b> {self.run_record.get('time_limit')}")

        solved_count = self.run_record.get("solved", 0)
        mistakes_count = self.run_record.get("mistakes", 0)
        total_count = solved_count + mistakes_count
        accuracy = int((solved_count / total_count) * 100) if total_count > 0 else 0

        stats_lbl = QLabel(
            f"<b>Solved:</b> <font color='#2ecc71'><b>{solved_count}</b></font> | "
            f"<b>Mistakes:</b> <font color='#e74c3c'><b>{mistakes_count}</b></font> | "
            f"<b>Accuracy:</b> <font color='#ff9800'><b>{accuracy}%</b></font>"
        )

        for lbl in (date_lbl, limit_lbl, stats_lbl):
            lbl.setStyleSheet("font-size: 12px; color: #bababa;")
        stats_lbl.setStyleSheet("font-size: 13px; color: #ffffff;")

        card_layout.addWidget(date_lbl)
        card_layout.addWidget(limit_lbl)
        card_layout.addWidget(stats_lbl)
        layout.addWidget(card)

        instructions = QLabel(
            "Double-click a puzzle below to load and analyze it on the board:"
        )
        instructions.setStyleSheet(
            "color: #8a8a8a; font-style: italic; font-size: 11px;"
        )
        layout.addWidget(instructions)

        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["Puzzle ID", "Rating", "Result", "Time"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.Stretch)
        header.setHighlightSections(False)

        puzzles = self.run_record.get("puzzles", [])
        self.table.setRowCount(len(puzzles))

        for row, p in enumerate(puzzles):
            pid_item = CenteredTableWidgetItem(p.get("puzzle_id", "Unknown"))
            rating_item = CenteredTableWidgetItem(str(p.get("rating", "-")))

            res = p.get("result", "failed")
            res_item = ResultTableWidgetItem(
                "Solved" if res == "solved" else "Failed", res == "solved"
            )

            dur_item = CenteredTableWidgetItem(f"{p.get('duration', 0)}s")

            self.table.setItem(row, 0, pid_item)
            self.table.setItem(row, 1, rating_item)
            self.table.setItem(row, 2, res_item)
            self.table.setItem(row, 3, dur_item)

        self.table.itemDoubleClicked.connect(self.on_item_double_clicked)
        layout.addWidget(self.table)

        close_btn = QPushButton("Close")
        close_btn.setObjectName("secondary_btn")
        close_btn.clicked.connect(self.accept)
        layout.addWidget(close_btn)

    def on_item_double_clicked(self, item):
        row = self.table.row(item)
        puzzles = self.run_record.get("puzzles", [])
        if 0 <= row < len(puzzles):
            self.reviewPuzzle.emit(puzzles[row])
            self.accept()


class PuzzleSolveApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Chess Puzzle Solver")
        icon_path = os.path.join(os.path.dirname(__file__), "resources", "icon.png")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
        self.resize(1150, 850)

        # Open DB connection
        self.db = PuzzleDatabase()

        # Migrate stats and run history from JSON files if they exist
        self.migrate_json_to_db()

        # Load persistent stats
        self.load_stats()

        # Setup Timers
        self.opponent_timer = QTimer(self)
        self.opponent_timer.setSingleShot(True)
        self.opponent_timer.timeout.connect(self.play_opponent_move)

        self.solution_timer = QTimer(self)
        self.solution_timer.setSingleShot(True)
        self.solution_timer.timeout.connect(self.play_next_solution_step)

        # Game State Variables
        self.board = chess.Board()
        self.puzzle_moves = []
        self.current_move_idx = 0
        self.player_color = chess.WHITE
        self.is_showing_solution = False
        self.current_puzzle_failed = False
        self.stats_updated = False
        self.hint_clicks = 0

        self.current_puzzle_id = ""
        self.current_puzzle_rating = "1500"
        self.current_puzzle_themes = ""
        self.current_puzzle_source = "Lichess Database"
        self.current_puzzle_fen = chess.STARTING_FEN

        # List of imported puzzles (PGN/JSON)
        self.import_puzzles = []

        # Timed Mode Variables
        self.is_timed_run_active = False
        self.timed_run_solved = 0
        self.timed_run_mistakes = 0
        self.time_remaining = 0
        self.current_puzzle_start_time = 0.0
        self.timed_run_puzzles_log = []
        self.run_history = []

        self.timed_run_timer = QTimer(self)
        self.timed_run_timer.setInterval(1000)
        self.timed_run_timer.timeout.connect(self.on_timed_run_tick)

        # Initialize UI components
        self.init_ui()

        # Load run history
        self.load_run_history()
        self.update_run_history_ui()

        # Apply dark mode theme stylesheet
        self.apply_theme()

        # Load initial puzzle from database
        QTimer.singleShot(100, self.query_lichess_puzzle)

    def init_ui(self):
        # Set up the menu bar
        self.setup_menu_bar()

        # Central widget with splitter to allow resizing the board & info panel
        splitter = QSplitter(Qt.Horizontal)
        self.setCentralWidget(splitter)

        # LEFT COLUMN (Board View & Controls)
        left_widget = QWidget()
        left_widget.setObjectName("left_panel")
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(15, 15, 15, 15)

        # Large title
        title_lbl = QLabel("CHESS PUZZLE SOLVER")
        title_lbl.setStyleSheet(
            "font-size: 20px; font-weight: bold; color: #ff9800; letter-spacing: 1px; margin-bottom: 5px;"
        )
        title_lbl.setAlignment(Qt.AlignCenter)
        left_layout.addWidget(title_lbl)

        # Status message label (Dynamic Alert box)
        self.status_lbl = QLabel("Select a puzzle to start.")
        self.update_status_label("Select a puzzle to start.", "info")
        left_layout.addWidget(self.status_lbl)

        # Board View
        self.board_view = BoardView()
        self.board_view.setStyleSheet("background-color: #161512; border: none;")
        self.board_view.setBackgroundBrush(QBrush(QColor("#161512")))
        self.board_view.moveMade.connect(self.on_move_made)
        left_layout.addWidget(self.board_view, stretch=1)

        # Row of board controls
        board_ctrls = QHBoxLayout()

        self.flip_btn = QPushButton("Flip Board")
        self.flip_btn.setIcon(self.style().standardIcon(QStyle.SP_BrowserReload))
        self.flip_btn.clicked.connect(self.board_view.flip_orientation)
        board_ctrls.addWidget(self.flip_btn)

        self.retry_btn = QPushButton("Retry")
        self.retry_btn.setIcon(self.style().standardIcon(QStyle.SP_BrowserReload))
        self.retry_btn.clicked.connect(self.retry_puzzle)
        board_ctrls.addWidget(self.retry_btn)

        self.hint_btn = QPushButton("Hint")
        self.hint_btn.setIcon(
            self.style().standardIcon(QStyle.SP_MessageBoxInformation)
        )
        self.hint_btn.clicked.connect(self.give_hint)
        board_ctrls.addWidget(self.hint_btn)

        self.solution_btn = QPushButton("Solution")
        self.solution_btn.setIcon(self.style().standardIcon(QStyle.SP_DialogYesButton))
        self.solution_btn.clicked.connect(self.show_solution)
        board_ctrls.addWidget(self.solution_btn)

        self.share_btn = QPushButton("Share")
        self.share_btn.setIcon(self.style().standardIcon(QStyle.SP_DialogSaveButton))
        self.share_menu = QMenu(self)

        self.copy_init_fen_act = QAction("Copy Initial FEN", self)
        self.copy_init_fen_act.triggered.connect(self.share_initial_fen)
        self.share_menu.addAction(self.copy_init_fen_act)

        self.copy_curr_fen_act = QAction("Copy Current FEN", self)
        self.copy_curr_fen_act.triggered.connect(self.share_current_fen)
        self.share_menu.addAction(self.copy_curr_fen_act)

        self.share_menu.addSeparator()

        self.copy_img_act = QAction("Copy Board Image", self)
        self.copy_img_act.triggered.connect(self.share_board_image)
        self.share_menu.addAction(self.copy_img_act)

        self.save_img_act = QAction("Save Board Image...", self)
        self.save_img_act.triggered.connect(self.save_board_image)
        self.share_menu.addAction(self.save_img_act)

        self.share_btn.setMenu(self.share_menu)
        board_ctrls.addWidget(self.share_btn)

        self.next_btn = QPushButton("Next Puzzle")
        self.next_btn.setObjectName("primary_btn")
        self.next_btn.setIcon(self.style().standardIcon(QStyle.SP_ArrowRight))
        self.next_btn.clicked.connect(self.load_next_puzzle)
        board_ctrls.addWidget(self.next_btn)

        left_layout.addLayout(board_ctrls)
        splitter.addWidget(left_widget)

        # RIGHT COLUMN (Info, Tabs, Stats, Move Log)
        right_widget = QWidget()
        right_widget.setObjectName("right_panel")
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(15, 15, 15, 15)
        right_layout.setSpacing(10)

        # 1. Statistics GroupBox
        stats_group = QGroupBox("TRAINING STATS")
        stats_layout = QHBoxLayout(stats_group)
        stats_layout.setContentsMargins(10, 15, 10, 10)

        self.user_rating_lbl = QLabel("Your Rating: 1500")
        self.user_rating_lbl.setStyleSheet(
            "font-size: 13px; font-weight: bold; color: #ff9800;"
        )
        stats_layout.addWidget(self.user_rating_lbl)

        self.solved_lbl = QLabel("Solved: 0")
        self.solved_lbl.setStyleSheet("font-size: 12px; color: #2ecc71;")
        stats_layout.addWidget(self.solved_lbl)

        self.failed_lbl = QLabel("Failed: 0")
        self.failed_lbl.setStyleSheet("font-size: 12px; color: #e74c3c;")
        stats_layout.addWidget(self.failed_lbl)

        self.success_rate_lbl = QLabel("Success Rate: 0%")
        self.success_rate_lbl.setStyleSheet("font-size: 12px; color: #bababa;")
        stats_layout.addWidget(self.success_rate_lbl)

        self.streak_lbl = QLabel("Streak: 0 🔥")
        self.streak_lbl.setStyleSheet(
            "font-size: 12px; font-weight: bold; color: #f39c12;"
        )
        stats_layout.addWidget(self.streak_lbl)

        right_layout.addWidget(stats_group)

        # 1.5 Play Mode Selection Group
        mode_group = QGroupBox("PLAY MODE")
        mode_layout = QVBoxLayout(mode_group)
        mode_layout.setContentsMargins(10, 15, 10, 10)
        mode_layout.setSpacing(6)

        mode_select_layout = QHBoxLayout()
        mode_select_layout.addWidget(QLabel("Mode:"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Classic Mode", "Timed Run"])
        self.mode_combo.currentIndexChanged.connect(self.on_mode_changed)
        mode_select_layout.addWidget(self.mode_combo, stretch=1)
        mode_layout.addLayout(mode_select_layout)

        # Hide Source Options Checkbox
        self.hide_sources_check = QCheckBox("Hide Source Options")
        self.hide_sources_check.setChecked(False)
        self.hide_sources_check.stateChanged.connect(self.toggle_sources_visibility)
        mode_layout.addWidget(self.hide_sources_check)

        # Container for Timed Mode controls
        self.timed_ctrl_widget = QWidget()
        timed_ctrl_layout = QVBoxLayout(self.timed_ctrl_widget)
        timed_ctrl_layout.setContentsMargins(0, 0, 0, 0)
        timed_ctrl_layout.setSpacing(6)

        time_limit_layout = QHBoxLayout()
        time_limit_layout.addWidget(QLabel("Time Limit:"))
        self.time_limit_combo = QComboBox()
        self.time_limit_combo.addItems(
            ["1 Minute", "3 Minutes", "5 Minutes", "10 Minutes"]
        )
        time_limit_layout.addWidget(self.time_limit_combo, stretch=1)
        timed_ctrl_layout.addLayout(time_limit_layout)

        self.start_timed_btn = QPushButton("Start Timed Run")
        self.start_timed_btn.setObjectName("secondary_btn")
        self.start_timed_btn.clicked.connect(self.toggle_timed_run)
        timed_ctrl_layout.addWidget(self.start_timed_btn)

        timer_stats_layout = QHBoxLayout()
        self.timer_lbl = QLabel("Time: 00:00")
        self.timer_lbl.setStyleSheet(
            "font-size: 14px; font-weight: bold; color: #ff9800;"
        )
        timer_stats_layout.addWidget(self.timer_lbl)

        self.timed_score_lbl = QLabel("Score: 0 | Mistakes: 0")
        self.timed_score_lbl.setStyleSheet(
            "font-size: 12px; font-weight: bold; color: #2ecc71;"
        )
        timer_stats_layout.addWidget(self.timed_score_lbl)
        timed_ctrl_layout.addLayout(timer_stats_layout)

        mode_layout.addWidget(self.timed_ctrl_widget)
        self.timed_ctrl_widget.setVisible(False)  # Hidden by default

        right_layout.addWidget(mode_group)

        # 2. Tabs for different sources
        self.tabs = QTabWidget()

        # Tab 1: Database Explorer
        db_tab = QWidget()
        db_tab.setObjectName("tab_page")
        db_layout = QVBoxLayout(db_tab)
        db_layout.setSpacing(8)

        # Rating filters
        rating_layout = QHBoxLayout()
        rating_layout.addWidget(QLabel("Min Rating:"))
        self.min_rating_spin = QSpinBox()
        self.min_rating_spin.setRange(300, 3500)
        self.min_rating_spin.setValue(1400)
        rating_layout.addWidget(self.min_rating_spin)

        rating_layout.addWidget(QLabel("Max Rating:"))
        self.max_rating_spin = QSpinBox()
        self.max_rating_spin.setRange(300, 3500)
        self.max_rating_spin.setValue(1600)
        rating_layout.addWidget(self.max_rating_spin)
        db_layout.addLayout(rating_layout)

        # Quick filters
        quick_layout = QHBoxLayout()
        ranges = [
            ("Easy", 1000, 1300),
            ("Medium", 1300, 1700),
            ("Hard", 1700, 2100),
            ("Expert", 2100, 2600),
        ]
        for label, low, high in ranges:
            btn = QPushButton(label)
            btn.clicked.connect(
                lambda checked, l_var=low, h=high: self.set_rating_range(l_var, h)
            )
            quick_layout.addWidget(btn)
        db_layout.addLayout(quick_layout)

        # Theme filter
        theme_layout = QHBoxLayout()
        theme_layout.addWidget(QLabel("Theme:"))
        self.theme_combo = QComboBox()
        self.update_theme_combo()
        theme_layout.addWidget(self.theme_combo, stretch=1)
        db_layout.addLayout(theme_layout)

        # Get random puzzle / Select DB layout
        db_btn_layout = QHBoxLayout()
        self.db_query_btn = QPushButton("Query Random Puzzle")
        self.db_query_btn.setObjectName("primary_btn")
        self.db_query_btn.clicked.connect(self.query_lichess_puzzle)
        db_btn_layout.addWidget(self.db_query_btn)

        self.db_select_btn = QPushButton("Select DB File...")
        self.db_select_btn.setObjectName("secondary_btn")
        self.db_select_btn.clicked.connect(self.select_lichess_db_file)
        db_btn_layout.addWidget(self.db_select_btn)

        db_layout.addLayout(db_btn_layout)

        self.tabs.addTab(db_tab, "Lichess DB")

        # Tab 2: PGN Paste
        pgn_tab = QWidget()
        pgn_tab.setObjectName("tab_page")
        pgn_layout = QVBoxLayout(pgn_tab)
        pgn_layout.setSpacing(6)

        self.pgn_input = QPlainTextEdit()
        self.pgn_input.setPlaceholderText('[FEN "..."]\n\n1. e4 e5 2. Nf3 Nc6 ...')
        pgn_layout.addWidget(self.pgn_input)

        pgn_opt_layout = QHBoxLayout()
        self.pgn_setup_check = QCheckBox("First move is opponent setup")
        self.pgn_setup_check.setChecked(True)
        pgn_opt_layout.addWidget(self.pgn_setup_check)

        self.pgn_file_btn = QPushButton("Open PGN File...")
        self.pgn_file_btn.setObjectName("secondary_btn")
        self.pgn_file_btn.clicked.connect(self.select_pgn_file)
        pgn_opt_layout.addWidget(self.pgn_file_btn)

        self.load_pgn_btn = QPushButton("Load PGN")
        self.load_pgn_btn.setObjectName("secondary_btn")
        self.load_pgn_btn.clicked.connect(self.load_pgn)
        pgn_opt_layout.addWidget(self.load_pgn_btn)
        pgn_layout.addLayout(pgn_opt_layout)

        self.pgn_list_widget = QListWidget()
        self.pgn_list_widget.setMaximumHeight(80)
        self.pgn_list_widget.itemClicked.connect(self.load_selected_pgn_puzzle)
        pgn_layout.addWidget(self.pgn_list_widget)

        self.tabs.addTab(pgn_tab, "Paste PGN")

        # Tab 3: JSON Paste
        json_tab = QWidget()
        json_tab.setObjectName("tab_page")
        json_layout = QVBoxLayout(json_tab)
        json_layout.setSpacing(6)

        self.json_input = QPlainTextEdit()
        self.json_input.setPlaceholderText(
            '[{"fen": "...", "moves": ["e2e4", "e7e5"], "info": {"rating": 1500}}]'
        )
        json_layout.addWidget(self.json_input)

        json_opt_layout = QHBoxLayout()
        self.json_setup_check = QCheckBox("First move is opponent setup")
        self.json_setup_check.setChecked(True)
        json_opt_layout.addWidget(self.json_setup_check)

        self.json_file_btn = QPushButton("Open JSON File...")
        self.json_file_btn.setObjectName("secondary_btn")
        self.json_file_btn.clicked.connect(self.select_json_file)
        json_opt_layout.addWidget(self.json_file_btn)

        self.load_json_btn = QPushButton("Load JSON")
        self.load_json_btn.setObjectName("secondary_btn")
        self.load_json_btn.clicked.connect(self.load_json)
        json_opt_layout.addWidget(self.load_json_btn)
        json_layout.addLayout(json_opt_layout)

        self.json_list_widget = QListWidget()
        self.json_list_widget.setMaximumHeight(80)
        self.json_list_widget.itemClicked.connect(self.load_selected_json_puzzle)
        json_layout.addWidget(self.json_list_widget)

        self.tabs.addTab(json_tab, "Paste JSON")

        right_layout.addWidget(self.tabs)

        # 3. Current Puzzle Info
        info_group = QGroupBox("PUZZLE DETAILS")
        info_layout = QVBoxLayout(info_group)
        info_layout.setSpacing(6)

        self.puzzle_id_lbl = QLabel("Puzzle ID: None")
        self.puzzle_rating_lbl = QLabel("Rating: -")
        self.puzzle_themes_lbl = QLabel("Themes: -")
        self.puzzle_source_lbl = QLabel("Source: -")

        info_layout.addWidget(self.puzzle_id_lbl)
        info_layout.addWidget(self.puzzle_rating_lbl)
        info_layout.addWidget(self.puzzle_themes_lbl)
        info_layout.addWidget(self.puzzle_source_lbl)

        self.lichess_btn = QPushButton("Open on Lichess ↗")
        self.lichess_btn.setToolTip("Open this puzzle on lichess.org")
        self.lichess_btn.clicked.connect(self.open_lichess_url)
        self.lichess_btn.setEnabled(False)
        info_layout.addWidget(self.lichess_btn)

        right_layout.addWidget(info_group)

        # 4. Move History Log
        history_group = QGroupBox("MOVE LOG")
        history_layout = QVBoxLayout(history_group)

        self.move_list_widget = QListWidget()
        self.move_list_widget.setFont(QFont("Consolas", 10))
        history_layout.addWidget(self.move_list_widget)

        right_layout.addWidget(history_group)

        # 5. Run History Group
        self.run_history_group = QGroupBox("RUN HISTORY")
        run_history_layout = QVBoxLayout(self.run_history_group)
        run_history_layout.setContentsMargins(10, 15, 10, 10)
        run_history_layout.setSpacing(6)

        self.run_history_list = QListWidget()
        self.run_history_list.setMaximumHeight(90)
        self.run_history_list.itemDoubleClicked.connect(self.view_run_details)
        run_history_layout.addWidget(self.run_history_list)

        clear_hist_btn = QPushButton("Clear History")
        clear_hist_btn.clicked.connect(self.clear_run_history)
        run_history_layout.addWidget(clear_hist_btn)

        right_layout.addWidget(self.run_history_group)
        self.run_history_group.setVisible(False)

        splitter.addWidget(right_widget)

        # Set splitter sizes (approx. 65% board, 35% info)
        splitter.setSizes([650, 350])

        # Initial stats display
        self.update_stats_ui()

    def apply_theme(self):
        qss_path = os.path.join(os.path.dirname(__file__), "resources", "styles.qss")
        if os.path.exists(qss_path):
            try:
                with open(qss_path, "r") as f:
                    self.setStyleSheet(f.read())
                return
            except Exception as e:
                print(f"Error loading styles.qss: {e}")

    # ------------------ STYLING & BANNER HELPERS ------------------

    def update_status_label(self, text, style_type="info"):
        self.status_lbl.setText(text)
        if style_type == "success":
            self.status_lbl.setStyleSheet(
                "background-color: #2e7d32; color: #ffffff; padding: 10px; font-weight: bold; border-radius: 4px; font-size: 13px;"
            )
        elif style_type == "error":
            self.status_lbl.setStyleSheet(
                "background-color: #c62828; color: #ffffff; padding: 10px; font-weight: bold; border-radius: 4px; font-size: 13px;"
            )
        elif style_type == "warning":
            self.status_lbl.setStyleSheet(
                "background-color: #e65100; color: #ffffff; padding: 10px; font-weight: bold; border-radius: 4px; font-size: 13px;"
            )
        else:  # info
            self.status_lbl.setStyleSheet(
                "background-color: #1565c0; color: #ffffff; padding: 10px; font-weight: bold; border-radius: 4px; font-size: 13px;"
            )

    def set_rating_range(self, low, high):
        self.min_rating_spin.setValue(low)
        self.max_rating_spin.setValue(high)
        self.query_lichess_puzzle()

    # ------------------ TIMED MODE CONTROLS ------------------

    def on_mode_changed(self, index):
        if index == 0:
            self.timed_ctrl_widget.setVisible(False)
            self.db_query_btn.setVisible(True)
            self.next_btn.setEnabled(True)
            self.hint_btn.setEnabled(True)
            self.solution_btn.setEnabled(True)
            self.retry_btn.setEnabled(True)
        else:
            self.timed_ctrl_widget.setVisible(True)
            self.db_query_btn.setVisible(False)
            self.next_btn.setEnabled(False)
            self.hint_btn.setEnabled(False)
            self.solution_btn.setEnabled(False)
            self.retry_btn.setEnabled(False)
            self.timer_lbl.setText("Time: 00:00")
            self.timed_score_lbl.setText("Score: 0 | Mistakes: 0")

    def toggle_sources_visibility(self, state):
        if state == Qt.Checked:
            self.tabs.setVisible(False)
        else:
            self.tabs.setVisible(True)

    def load_run_history(self):
        try:
            self.run_history = self.db.load_runs_db()
        except Exception as e:
            print(f"Error loading run history from DB: {e}")
            self.run_history = []

    def save_run_history(self):
        # Persisted via self.db.save_run_db directly in end_timed_run
        pass

    def update_run_history_ui(self):
        self.run_history_list.clear()
        for idx, run in enumerate(reversed(self.run_history)):
            solved = run.get("solved", 0)
            mistakes = run.get("mistakes", 0)
            limit = run.get("time_limit", "Unknown")
            date_str = run.get("date", "Unknown")
            display_str = f"{date_str} - Solved: {solved} | Fail: {mistakes} ({limit})"
            item = QListWidgetItem(display_str)
            original_idx = len(self.run_history) - 1 - idx
            item.setData(Qt.UserRole, original_idx)
            self.run_history_list.addItem(item)

    def view_run_details(self, item):
        original_idx = item.data(Qt.UserRole)
        if 0 <= original_idx < len(self.run_history):
            run = self.run_history[original_idx]
            dialog = RunReviewDialog(run, self)
            dialog.reviewPuzzle.connect(self.load_review_puzzle)
            dialog.exec_()

    def load_review_puzzle(self, puzzle_data):
        self.mode_combo.setCurrentIndex(0)  # Switch to Classic Mode
        self.on_mode_changed(0)

        self.current_puzzle_id = puzzle_data.get("puzzle_id")
        self.current_puzzle_rating = puzzle_data.get("rating")
        self.current_puzzle_themes = "Run Review"
        self.current_puzzle_source = "Run Review"
        self.current_puzzle_fen = puzzle_data.get("fen")

        self.update_puzzle_info_ui()
        self.stats_updated = False

        self.setup_puzzle(
            puzzle_data.get("fen"),
            puzzle_data.get("moves"),
            {"rating": self.current_puzzle_rating},
            is_first_move_setup=True,
        )

    def clear_run_history(self):
        try:
            self.db.clear_runs_db()
        except Exception as e:
            print(f"Error clearing runs from DB: {e}")
        self.run_history = []
        self.update_run_history_ui()
        self.update_status_label("Run history cleared.", "info")

    def toggle_timed_run(self):
        if not self.is_timed_run_active:
            self.is_timed_run_active = True
            self.mode_combo.setEnabled(False)
            self.tabs.setEnabled(False)
            self.start_timed_btn.setText("Stop Timed Run")
            self.start_timed_btn.setObjectName("danger_btn")
            self.apply_theme()

            limit_text = self.time_limit_combo.currentText()
            if "1 Minute" in limit_text:
                self.time_remaining = 60
            elif "3 Minutes" in limit_text:
                self.time_remaining = 180
            elif "5 Minutes" in limit_text:
                self.time_remaining = 300
            else:
                self.time_remaining = 600

            self.timed_run_solved = 0
            self.timed_run_mistakes = 0
            self.timed_run_puzzles_log = []  # Reset run log
            self.update_timer_label()
            self.update_timed_stats_ui()

            self.timed_run_timer.start()
            self.load_next_puzzle()
        else:
            self.end_timed_run(time_up=False)

    def on_timed_run_tick(self):
        if not self.is_timed_run_active:
            return
        self.time_remaining -= 1
        self.update_timer_label()
        if self.time_remaining <= 0:
            self.end_timed_run(time_up=True)

    def end_timed_run(self, time_up=True):
        self.is_timed_run_active = False
        self.timed_run_timer.stop()

        self.mode_combo.setEnabled(True)
        # Enable tabs only if not hidden by checkbox
        if not self.hide_sources_check.isChecked():
            self.tabs.setEnabled(True)
            self.tabs.setVisible(True)
        else:
            self.tabs.setEnabled(True)
            self.tabs.setVisible(False)

        self.start_timed_btn.setText("Start Timed Run")
        self.start_timed_btn.setObjectName("secondary_btn")
        self.apply_theme()

        self.board_view.set(viewOnly=True)

        if time_up:
            self.update_status_label(
                f"Time's up! Solved: {self.timed_run_solved} | Mistakes: {self.timed_run_mistakes}",
                "success",
            )

            # Save run record
            limit_text = self.time_limit_combo.currentText()
            date_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            try:
                self.db.save_run_db(
                    date_str,
                    limit_text,
                    self.timed_run_solved,
                    self.timed_run_mistakes,
                    self.timed_run_puzzles_log,
                )
            except Exception as e:
                print(f"Error saving run to DB: {e}")

            self.load_run_history()
            self.update_run_history_ui()

            from PyQt5.QtWidgets import QMessageBox

            QMessageBox.information(
                self,
                "Timed Run Finished!",
                f"Congratulations! You solved {self.timed_run_solved} puzzle(s) with {self.timed_run_mistakes} mistake(s)!",
            )
        else:
            self.update_status_label("Timed Run stopped.", "info")

    def update_timer_label(self):
        mins = self.time_remaining // 60
        secs = self.time_remaining % 60
        self.timer_lbl.setText(f"Time: {mins:02d}:{secs:02d}")

    def update_timed_stats_ui(self):
        self.timed_score_lbl.setText(
            f"Score: {self.timed_run_solved} | Mistakes: {self.timed_run_mistakes}"
        )

    # ------------------ PUZZLE STATE MANAGEMENT ------------------

    def setup_puzzle(self, fen, moves, info, is_first_move_setup=True):
        """
        Initializes a puzzle position, clears state, and triggers the opponent setup move.
        """
        if self.opponent_timer.isActive():
            self.opponent_timer.stop()
        if self.solution_timer.isActive():
            self.solution_timer.stop()

        self.is_showing_solution = False
        self.current_puzzle_failed = False
        self.hint_clicks = 0
        self.current_puzzle_fen = fen

        self.board = chess.Board(fen)

        # Parse moves to chess.Move objects
        parsed_moves = []
        for m in moves:
            if isinstance(m, str):
                try:
                    parsed_moves.append(chess.Move.from_uci(m))
                except ValueError:
                    try:
                        parsed_moves.append(self.board.parse_san(m))
                    except ValueError:
                        print(f"Skipping invalid move: {m}")
            elif isinstance(m, chess.Move):
                parsed_moves.append(m)

        self.puzzle_moves = parsed_moves

        # Determine player's color
        # Player is the side whose turn starts after the setup move (if any) is pushed
        if is_first_move_setup and len(self.puzzle_moves) > 0:
            setup_board = chess.Board(fen)
            setup_move = self.puzzle_moves[0]
            if setup_move in setup_board.legal_moves:
                setup_board.push(setup_move)
                self.player_color = setup_board.turn
            else:
                self.player_color = setup_board.turn
        else:
            self.player_color = self.board.turn

        # Formulate formatted move history
        self.history_items = self.format_move_history(
            fen, self.puzzle_moves, is_first_move_setup
        )

        # Set the board view orientation to player's color, start with starting FEN
        self.board_view.set(
            fen=fen,
            orientation=self.player_color,
            lastMove=None,
            selected=None,
            viewOnly=True,  # Lock board during setup animation
            premoves=[],
        )

        self.current_move_idx = 0
        self.update_move_history_list()

        if is_first_move_setup and len(self.puzzle_moves) > 0:
            self.update_status_label("Opponent is playing their move...", "warning")
            self.current_move_idx = 1
            # Animate the setup move with a 800ms delay
            QTimer.singleShot(800, lambda: self.play_setup_move(self.puzzle_moves[0]))
        else:
            self.current_move_idx = 0
            self.board_view.set(viewOnly=False)
            self.update_board_dests()
            self.update_status_label(
                f"Your Turn: Find the best move! ({'White' if self.player_color == chess.WHITE else 'Black'} to play)",
                "info",
            )
            self.update_move_history_list()
            self.current_puzzle_start_time = time.time()

    def play_setup_move(self, move):
        if move in self.board.legal_moves:
            self.board.push(move)
            self.board_view.set(fen=self.board.fen(), lastMove=move, viewOnly=False)
            self.update_board_dests()
            self.update_move_history_list()
            self.update_status_label(
                f"Your Turn: Find the best move! ({'White' if self.player_color == chess.WHITE else 'Black'} to play)",
                "info",
            )
            self.current_puzzle_start_time = time.time()
        else:
            # Fallback if move is somehow not legal
            self.board_view.set(viewOnly=False)
            self.update_board_dests()
            self.update_status_label("Your Turn: Find the best move!", "info")
            self.current_puzzle_start_time = time.time()

    def update_board_dests(self):
        # Calculate valid destinations to enforce chess ground highlights and validation
        dests = {}
        for move in self.board.legal_moves:
            if move.from_square not in dests:
                dests[move.from_square] = []
            dests[move.from_square].append(move.to_square)

        self.board_view.set(
            movable={"dests": dests, "color": self.player_color},
            premovable={"enabled": True, "showDests": True},
        )

    # ------------------ EVENT HANDLERS & MOVES ------------------

    def on_move_made(self, move):
        if self.is_showing_solution:
            return

        # Handle pawn promotion choosing
        piece = self.board.piece_at(move.from_square)
        if piece and piece.piece_type == chess.PAWN:
            is_promotion = (
                chess.square_rank(move.to_square) == 7 and piece.color == chess.WHITE
            ) or (chess.square_rank(move.to_square) == 0 and piece.color == chess.BLACK)

            if is_promotion:
                if self.board.turn == piece.color:
                    dialog = PromotionDialog(piece.color, self)
                    promo_type = [chess.QUEEN]
                    dialog.pieceSelected.connect(lambda t: promo_type.__setitem__(0, t))
                    dialog.exec_()
                    move.promotion = promo_type[0]
                else:
                    if not move.promotion:
                        move.promotion = chess.QUEEN

        if self.current_move_idx >= len(self.puzzle_moves):
            return

        correct_move = self.puzzle_moves[self.current_move_idx]

        if move == correct_move:
            # Move is CORRECT!
            self.board.push(move)
            self.current_move_idx += 1

            # Update Board View
            self.board_view.set(fen=self.board.fen(), lastMove=move, selected=None)
            self.update_move_history_list()

            if self.current_move_idx == len(self.puzzle_moves):
                self.puzzle_completed(success=True)
            else:
                # Play opponent auto-move next after delay
                self.update_status_label("Correct! Opponent is thinking...", "warning")
                self.opponent_timer.start(800)
        else:
            # Move is INCORRECT!
            if self.is_timed_run_active:
                self.timed_run_mistakes += 1
                self.update_timed_stats_ui()

                correct_move = self.puzzle_moves[self.current_move_idx]
                correct_san = self.board.san(correct_move)
                self.update_status_label(
                    f"Incorrect! Correct was: {correct_san}", "error"
                )

                # Record duration and fail status
                duration = round(time.time() - self.current_puzzle_start_time, 1)
                self.timed_run_puzzles_log.append(
                    {
                        "puzzle_id": self.current_puzzle_id,
                        "fen": self.current_puzzle_fen,
                        "moves": [m.uci() for m in self.puzzle_moves],
                        "rating": self.current_puzzle_rating,
                        "result": "failed",
                        "duration": duration,
                    }
                )

                # Show correct move in move log list before skipping
                self.current_move_idx += 1
                self.update_move_history_list()

                # Lock board immediately
                self.board_view.set(viewOnly=True)

                # Show correct move on board
                self.board.push(correct_move)
                self.board_view.set(fen=self.board.fen(), lastMove=correct_move)

                # Lowered delay to load next puzzle automatically (600ms instead of 1000ms)
                QTimer.singleShot(600, self.load_next_puzzle)
                return

            self.update_status_label("Incorrect move! Try again.", "error")

            # Record failure in stats on first mistake
            if not self.current_puzzle_failed:
                self.current_puzzle_failed = True
                if not self.stats_updated:
                    change = self.update_rating(
                        self.current_puzzle_rating, solved=False
                    )
                    self.failed_count += 1
                    self.streak = 0
                    self.save_stats()
                    self.update_stats_ui()
                    self.update_status_label(
                        f"Incorrect move! Rating: {change} ({self.user_rating})",
                        "error",
                    )
                    self.stats_updated = True

            # Lock the board briefly so the user can't make another move while it's resetting
            self.board_view.set(viewOnly=True)

            # Postpone resetting the board state to let the piece drop animation finish,
            # then slide/snap it back to its correct position.
            def reset_incorrect_move():
                self.board_view.set(
                    fen=self.board.fen(),
                    selected=None,
                    premoves=[],
                    viewOnly=False
                )
                self.update_board_dests()

            QTimer.singleShot(600, reset_incorrect_move)

    def play_opponent_move(self):
        if self.current_move_idx < len(self.puzzle_moves):
            opp_move = self.puzzle_moves[self.current_move_idx]
            if opp_move in self.board.legal_moves:
                self.board.push(opp_move)
                self.current_move_idx += 1

                # Push state to board view (this automatically fires any queued premoves)
                self.board_view.set(fen=self.board.fen(), lastMove=opp_move)
                self.update_board_dests()
                self.update_move_history_list()

                if self.current_move_idx == len(self.puzzle_moves):
                    self.puzzle_completed(success=True)
                else:
                    self.update_status_label(
                        f"Your Turn: Find the best move! ({'White' if self.player_color == chess.WHITE else 'Black'} to play)",
                        "info",
                    )
            else:
                print(f"Error: Opponent move {opp_move} is illegal!")

    def puzzle_completed(self, success):
        self.board_view.set(viewOnly=True)

        if success:
            if not self.stats_updated:
                # First try solve!
                change = self.update_rating(self.current_puzzle_rating, solved=True)
                self.solved_count += 1
                self.streak += 1
                self.save_stats()
                self.update_stats_ui()
                self.update_status_label(
                    f"Success! Puzzle solved! Rating: +{change} ({self.user_rating})",
                    "success",
                )
                self.stats_updated = True
            else:
                # Eventually solved (retry or with mistakes)
                self.update_status_label(
                    "Success! Puzzle solved! (with mistakes)", "success"
                )

            if self.is_timed_run_active:
                duration = round(time.time() - self.current_puzzle_start_time, 1)
                self.timed_run_puzzles_log.append(
                    {
                        "puzzle_id": self.current_puzzle_id,
                        "fen": self.current_puzzle_fen,
                        "moves": [m.uci() for m in self.puzzle_moves],
                        "rating": self.current_puzzle_rating,
                        "result": "solved" if not self.current_puzzle_failed else "failed",
                        "duration": duration,
                    }
                )
                self.timed_run_solved += 1
                self.update_timed_stats_ui()
                # Lowered delay to load next puzzle automatically (300ms instead of 600ms)
                QTimer.singleShot(300, self.load_next_puzzle)
        else:
            self.update_status_label("Puzzle ended.", "info")

    # ------------------ CONTROLS & HINTS ------------------

    def give_hint(self):
        if self.current_move_idx >= len(self.puzzle_moves) or self.is_showing_solution:
            return

        next_move = self.puzzle_moves[self.current_move_idx]
        self.hint_clicks += 1

        # Mark puzzle as failed for rating when hint is used
        if not self.current_puzzle_failed and not self.stats_updated:
            self.current_puzzle_failed = True
            self.update_rating(self.current_puzzle_rating, solved=False)
            self.failed_count += 1
            self.streak = 0
            self.save_stats()
            self.update_stats_ui()
            self.stats_updated = True

        if self.hint_clicks == 1:
            # Highlight source piece
            self.board_view.set(selected=next_move.from_square)
            self.update_status_label(
                f"Hint: Move the piece on {chess.square_name(next_move.from_square)}.",
                "warning",
            )
        else:
            # Show exact move SAN
            san = self.board.san(next_move)
            self.update_status_label(f"Hint: Play the move {san}.", "warning")

    def show_solution(self):
        if self.current_move_idx >= len(self.puzzle_moves):
            return

        self.is_showing_solution = True
        self.board_view.set(viewOnly=True)
        self.update_status_label("Showing solution...", "warning")

        # Mark as failed
        if not self.current_puzzle_failed and not self.stats_updated:
            self.current_puzzle_failed = True
            self.update_rating(self.current_puzzle_rating, solved=False)
            self.failed_count += 1
            self.streak = 0
            self.save_stats()
            self.update_stats_ui()
            self.stats_updated = True

        self.play_next_solution_step()

    def play_next_solution_step(self):
        if not self.is_showing_solution:
            return

        if self.current_move_idx < len(self.puzzle_moves):
            move = self.puzzle_moves[self.current_move_idx]
            if move in self.board.legal_moves:
                self.board.push(move)
                self.current_move_idx += 1

                self.board_view.set(fen=self.board.fen(), lastMove=move)
                self.update_move_history_list()

                # Step every 1000ms
                self.solution_timer.start(1000)
            else:
                self.is_showing_solution = False
                self.update_status_label(
                    "Solution stopped: illegal move encountered.", "error"
                )
        else:
            self.is_showing_solution = False
            self.update_status_label("Solution completed!", "success")

    def retry_puzzle(self):
        if not self.current_puzzle_fen:
            return

        # Reset state back to original FEN
        self.setup_puzzle(
            self.current_puzzle_fen,
            self.puzzle_moves,
            {
                "rating": self.current_puzzle_rating,
                "themes": self.current_puzzle_themes,
            },
            is_first_move_setup=(
                self.current_puzzle_source == "Lichess Database"
                or (
                    self.current_puzzle_source == "JSON Import"
                    and self.json_setup_check.isChecked()
                )
                or (
                    self.current_puzzle_source == "PGN Import"
                    and self.pgn_setup_check.isChecked()
                )
            ),
        )

    def load_next_puzzle(self):
        if self.current_puzzle_source == "Lichess Database":
            self.query_lichess_puzzle()
        elif self.current_puzzle_source == "JSON Import":
            current_row = self.json_list_widget.currentRow()
            next_row = (
                (current_row + 1) % len(self.import_puzzles)
                if self.import_puzzles
                else -1
            )
            if next_row != -1:
                self.json_list_widget.setCurrentRow(next_row)
                self.load_selected_json_puzzle()
        elif self.current_puzzle_source == "PGN Import":
            current_row = self.pgn_list_widget.currentRow()
            next_row = (
                (current_row + 1) % len(self.import_puzzles)
                if self.import_puzzles
                else -1
            )
            if next_row != -1:
                self.pgn_list_widget.setCurrentRow(next_row)
                self.load_selected_pgn_puzzle()

    # ------------------ SOURCE LOADER WORKFLOWS ------------------

    def query_lichess_puzzle(self):
        if not self.db.db_loaded:
            self.update_status_label("No Lichess database loaded. Please select a database file.", "error")
            return

        min_rating = self.min_rating_spin.value()
        max_rating = self.max_rating_spin.value()
        theme = self.theme_combo.currentText()

        self.update_status_label("Querying database...", "warning")

        try:
            row = self.db.fetch_random_puzzle(min_rating, max_rating, theme)
            if row is None:
                self.update_status_label("No puzzles found matching filters.", "error")
                return

            puzzle_id, fen, moves_str, rating, themes_str = row
            moves = moves_str.split()

            # Resolve theme names from IDs
            theme_ids = [int(x) for x in themes_str.split()]
            theme_names = self.db.get_theme_names(theme_ids)
            themes_display = ", ".join(theme_names)

            self.current_puzzle_id = puzzle_id
            self.current_puzzle_rating = rating
            self.current_puzzle_themes = themes_display
            self.current_puzzle_source = "Lichess Database"
            self.current_puzzle_fen = fen

            self.update_puzzle_info_ui()

            self.stats_updated = False
            self.setup_puzzle(
                fen,
                moves,
                {"rating": rating, "themes": themes_display},
                is_first_move_setup=True,
            )

        except Exception as e:
            self.update_status_label(f"Database error: {str(e)}", "error")

    def load_pgn(self):
        text = self.pgn_input.toPlainText().strip()
        if not text:
            self.update_status_label("Please paste PGN text first.", "warning")
            return

        try:
            pgn_io = io.StringIO(text)
            self.import_puzzles = []
            while True:
                game = chess.pgn.read_game(pgn_io)
                if game is None:
                    break

                fen = game.headers.get("FEN", chess.STARTING_FEN)

                # Traverese mainline moves
                moves = []
                node = game
                while node.variations:
                    next_node = node.variation(0)
                    moves.append(next_node.move)
                    node = next_node

                info = {
                    "puzzle_id": game.headers.get(
                        "PuzzleId", f"PGN-{len(self.import_puzzles)+1}"
                    ),
                    "rating": game.headers.get("Rating", "Unknown"),
                    "white": game.headers.get("White", "White"),
                    "black": game.headers.get("Black", "Black"),
                    "event": game.headers.get("Event", "PGN Import"),
                }

                self.import_puzzles.append({"fen": fen, "moves": moves, "info": info})

            if not self.import_puzzles:
                raise ValueError("No valid games found in PGN.")

            self.pgn_list_widget.clear()
            items = []
            for idx, p in enumerate(self.import_puzzles):
                rating = p["info"].get("rating", "Unknown")
                event = p["info"].get("event", "Game")
                items.append(f"PGN #{idx + 1}: {event} ({rating})")
            self.pgn_list_widget.setUpdatesEnabled(False)
            self.pgn_list_widget.addItems(items)
            self.pgn_list_widget.setUpdatesEnabled(True)

            self.pgn_list_widget.setCurrentRow(0)
            self.load_selected_pgn_puzzle()
            self.update_status_label(
                f"Successfully loaded {len(self.import_puzzles)} PGN puzzle(s)!",
                "success",
            )
        except Exception as e:
            self.update_status_label(f"Error loading PGN: {str(e)}", "error")

    def load_selected_pgn_puzzle(self):
        row = self.pgn_list_widget.currentRow()
        if 0 <= row < len(self.import_puzzles):
            p = self.import_puzzles[row]
            fen = p.get("fen", chess.STARTING_FEN)
            moves = p.get("moves", [])
            info = p.get("info", {})

            self.current_puzzle_id = info.get("puzzle_id", f"PGN-{row+1}")
            try:
                self.current_puzzle_rating = int(info.get("rating", 1500))
            except ValueError:
                self.current_puzzle_rating = "Unknown"

            self.current_puzzle_themes = (
                f"White: {info.get('white')} vs Black: {info.get('black')}"
            )
            self.current_puzzle_source = "PGN Import"
            self.current_puzzle_fen = fen

            self.update_puzzle_info_ui()
            self.stats_updated = False
            self.setup_puzzle(
                fen, moves, info, is_first_move_setup=self.pgn_setup_check.isChecked()
            )

    def load_json(self):
        text = self.json_input.toPlainText().strip()
        if not text:
            self.update_status_label("Please paste JSON text first.", "warning")
            return

        try:
            data = json.loads(text)
            if isinstance(data, dict):
                self.import_puzzles = [data]
            elif isinstance(data, list):
                self.import_puzzles = data
            else:
                raise ValueError("JSON must be a puzzle object or array.")

            self.json_list_widget.clear()
            items = []
            for idx, p in enumerate(self.import_puzzles):
                rating = p.get("info", {}).get("rating", "Unknown")
                items.append(f"JSON Puzzle #{idx + 1} (Rating: {rating})")
            self.json_list_widget.setUpdatesEnabled(False)
            self.json_list_widget.addItems(items)
            self.json_list_widget.setUpdatesEnabled(True)

            self.json_list_widget.setCurrentRow(0)
            self.load_selected_json_puzzle()
            self.update_status_label(
                f"Successfully loaded {len(self.import_puzzles)} JSON puzzle(s)!",
                "success",
            )
        except Exception as e:
            self.update_status_label(f"Error loading JSON: {str(e)}", "error")

    def load_selected_json_puzzle(self):
        row = self.json_list_widget.currentRow()
        if 0 <= row < len(self.import_puzzles):
            p = self.import_puzzles[row]
            fen = p.get("fen", chess.STARTING_FEN)
            moves = p.get("moves", [])
            if isinstance(moves, str):
                moves = moves.split()
            info = p.get("info", {})

            self.current_puzzle_id = info.get("puzzle_id", f"JSON-{row+1}")
            try:
                self.current_puzzle_rating = int(info.get("rating", 1500))
            except ValueError:
                self.current_puzzle_rating = "Unknown"

            theme_display = info.get("themes", "Custom")
            if isinstance(theme_display, list):
                theme_display = ", ".join(theme_display)
            self.current_puzzle_themes = theme_display
            self.current_puzzle_source = "JSON Import"
            self.current_puzzle_fen = fen

            self.update_puzzle_info_ui()
            self.stats_updated = False
            self.setup_puzzle(
                fen, moves, info, is_first_move_setup=self.json_setup_check.isChecked()
            )

    def update_puzzle_info_ui(self):
        self.puzzle_id_lbl.setText(f"<b>Puzzle ID:</b> {self.current_puzzle_id}")
        self.puzzle_rating_lbl.setText(f"<b>Rating:</b> {self.current_puzzle_rating}")
        self.puzzle_themes_lbl.setText(f"<b>Themes:</b> {self.current_puzzle_themes}")
        self.puzzle_source_lbl.setText(f"<b>Source:</b> {self.current_puzzle_source}")

        # Check if it's a valid Lichess DB puzzle ID (5 characters)
        if (
            len(self.current_puzzle_id) == 5
            and self.current_puzzle_source == "Lichess Database"
        ):
            self.lichess_btn.setEnabled(True)
        else:
            self.lichess_btn.setEnabled(False)

    def open_lichess_url(self):
        if self.current_puzzle_id:
            url = QUrl(f"https://lichess.org/training/{self.current_puzzle_id}")
            QDesktopServices.openUrl(url)

    def share_initial_fen(self):
        if not hasattr(self, "current_puzzle_fen") or not self.current_puzzle_fen:
            self.update_status_label("No active puzzle to copy FEN from.", "warning")
            return
        QApplication.clipboard().setText(self.current_puzzle_fen)
        self.update_status_label("Initial FEN copied to clipboard!", "success")

    def share_current_fen(self):
        if not hasattr(self, "board") or not self.board:
            self.update_status_label("No active board state to copy FEN from.", "warning")
            return
        QApplication.clipboard().setText(self.board.fen())
        self.update_status_label("Current FEN copied to clipboard!", "success")

    def share_board_image(self):
        if not hasattr(self, "board_view") or not self.board_view:
            self.update_status_label("No chessboard to capture.", "warning")
            return
        pixmap = self.board_view.grab()
        QApplication.clipboard().setPixmap(pixmap)
        self.update_status_label("Board image copied to clipboard!", "success")

    def save_board_image(self):
        if not hasattr(self, "board_view") or not self.board_view:
            self.update_status_label("No chessboard to save.", "warning")
            return
        pixmap = self.board_view.grab()
        options = QFileDialog.Options()
        file_path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Board Image",
            "chessboard.png",
            "PNG Files (*.png);;JPEG Files (*.jpg *.jpeg);;All Files (*)",
            options=options,
        )
        if file_path:
            if pixmap.save(file_path):
                self.update_status_label(
                    f"Board image saved to {os.path.basename(file_path)}!", "success"
                )
            else:
                self.update_status_label("Failed to save board image.", "error")

    # ------------------ MOVES FORMATTING ------------------

    def format_move_history(self, start_fen, moves_list, is_first_move_setup=True):
        """
        Creates a list of display strings and flags representing the SAN moves of the puzzle.
        Properly handles ply numbers and turn markers (e.g. 1. e4 setup, 1. ... e5 player).
        """
        temp_board = chess.Board(start_fen)
        history_items = []

        fullmove_number = temp_board.fullmove_number

        for i, move in enumerate(moves_list):
            if move in temp_board.legal_moves:
                san = temp_board.san(move)
                is_white_turn = temp_board.turn

                # Determine player vs opponent vs setup label
                is_player_move = False
                if is_first_move_setup:
                    if i == 0:
                        label = "[Setup]"
                    elif i % 2 == 1:
                        label = "[Player]"
                        is_player_move = True
                    else:
                        label = "[Opponent]"
                else:
                    if i % 2 == 0:
                        label = "[Player]"
                        is_player_move = True
                    else:
                        label = "[Opponent]"

                # Format using algebraic notation
                if is_white_turn:
                    display_str = f"{fullmove_number}. {san:<6} {label}"
                else:
                    display_str = f"{fullmove_number}. ... {san:<6} {label}"
                    fullmove_number += 1

                history_items.append((display_str, is_player_move))
                temp_board.push(move)
            else:
                history_items.append((f"{move.uci()} (Illegal)", False))

        return history_items

    def update_move_history_list(self):
        self.move_list_widget.clear()

        # Display moves only up to current_move_idx
        for idx in range(min(self.current_move_idx, len(self.history_items))):
            display_str, is_player = self.history_items[idx]
            item = QListWidgetItem(display_str)

            if idx == self.current_move_idx - 1:
                # Highlight active latest move
                item.setFont(QFont("Consolas", 10, QFont.Bold))
                item.setBackground(QColor("#3d3b36"))
                item.setForeground(
                    QColor("#ff9800") if is_player else QColor("#29b6f6")
                )
            else:
                # Dim color code for completed moves
                item.setForeground(
                    QColor("#2e7d32") if is_player else QColor("#7d7b76")
                )

            self.move_list_widget.addItem(item)

        self.move_list_widget.scrollToBottom()

    # ------------------ RATINGS & STATS PERSISTENCE ------------------

    def load_stats(self):
        try:
            solved, failed, rating, streak = self.db.load_stats_db()
            self.solved_count = solved
            self.failed_count = failed
            self.user_rating = rating
            self.streak = streak
        except Exception as e:
            print(f"Error loading stats from DB: {e}")
            self.solved_count = 0
            self.failed_count = 0
            self.user_rating = 1500
            self.streak = 0

    def migrate_json_to_db(self):
        # 1. Migrate stats
        stats_file = "puzzle_stats.json"
        if os.path.exists(stats_file):
            try:
                with open(stats_file, "r") as f:
                    data = json.load(f)

                # Load stats currently in DB. If they are default, overwrite with JSON stats
                solved, failed, rating, streak = self.db.load_stats_db()
                if solved == 0 and failed == 0 and rating == 1500 and streak == 0:
                    json_solved = data.get("solved_count", 0)
                    json_failed = data.get("failed_count", 0)
                    json_rating = data.get("user_rating", 1500)
                    json_streak = data.get("streak", 0)

                    self.db.save_stats_db(
                        json_solved, json_failed, json_rating, json_streak
                    )
                    print(
                        f"Migrated stats from JSON: {json_solved} solved, {json_failed} failed, {json_rating} rating, {json_streak} streak"
                    )

                # Rename stats file to backup
                os.rename(stats_file, stats_file + ".bak")
            except Exception as e:
                print(f"Error migrating stats from JSON: {e}")

        # 2. Migrate run history
        history_file = "run_history.json"
        if os.path.exists(history_file):
            try:
                with open(history_file, "r") as f:
                    runs_data = json.load(f)

                if isinstance(runs_data, list):
                    # Check if DB runs table is empty
                    db_runs = self.db.load_runs_db()
                    if len(db_runs) == 0:
                        for run in runs_data:
                            date_str = run.get("date", "")
                            time_limit = run.get("time_limit", "")
                            solved = run.get("solved", 0)
                            mistakes = run.get("mistakes", 0)
                            puzzles = run.get("puzzles", [])
                            self.db.save_run_db(
                                date_str, time_limit, solved, mistakes, puzzles
                            )
                        print(f"Migrated {len(runs_data)} runs from JSON to DB.")

                # Rename history file to backup
                os.rename(history_file, history_file + ".bak")
            except Exception as e:
                print(f"Error migrating run history from JSON: {e}")

    def save_stats(self):
        try:
            self.db.save_stats_db(
                self.solved_count, self.failed_count, self.user_rating, self.streak
            )
        except Exception as e:
            print(f"Error saving stats to DB: {e}")

    def update_stats_ui(self):
        self.solved_lbl.setText(f"Solved: {self.solved_count}")
        self.failed_lbl.setText(f"Failed: {self.failed_count}")

        total = self.solved_count + self.failed_count
        rate = int((self.solved_count / total) * 100) if total > 0 else 0
        self.success_rate_lbl.setText(f"Success Rate: {rate}%")

        self.user_rating_lbl.setText(f"Your Rating: {self.user_rating}")
        self.streak_lbl.setText(f"Streak: {self.streak} 🔥")

    def update_rating(self, puzzle_rating, solved):
        # Fallback for non-numeric puzzle ratings
        try:
            p_rating = int(puzzle_rating)
        except ValueError:
            p_rating = self.user_rating

        # Simplified Elo rating update formula
        expected = 1.0 / (1.0 + 10.0 ** ((p_rating - self.user_rating) / 400.0))
        actual = 1.0 if solved else 0.0
        change = int(32.0 * (actual - expected))

        # Enforce minimum change values to make it feel responsive
        if solved and change < 2:
            change = 2
        elif not solved and change > -2:
            change = -2

        self.user_rating += change
        return change

    def setup_menu_bar(self):
        menubar = self.menuBar()
        
        # File Menu
        file_menu = menubar.addMenu("&File")
        
        open_db_act = QAction("Open &Lichess Database...", self)
        open_db_act.triggered.connect(self.select_lichess_db_file)
        file_menu.addAction(open_db_act)
        
        open_pgn_act = QAction("Open &PGN File...", self)
        open_pgn_act.triggered.connect(self.select_pgn_file)
        file_menu.addAction(open_pgn_act)
        
        open_json_act = QAction("Open &JSON File...", self)
        open_json_act.triggered.connect(self.select_json_file)
        file_menu.addAction(open_json_act)
        
        file_menu.addSeparator()
        
        exit_act = QAction("E&xit", self)
        exit_act.triggered.connect(self.close)
        file_menu.addAction(exit_act)
        
        # View Menu
        view_menu = menubar.addMenu("&View")
        
        self.toggle_history_act = QAction("Show &Run History", self)
        self.toggle_history_act.setCheckable(True)
        self.toggle_history_act.setChecked(False)
        self.toggle_history_act.triggered.connect(self.toggle_run_history_visibility)
        view_menu.addAction(self.toggle_history_act)

    def select_lichess_db_file(self):
        options = QFileDialog.Options()
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Lichess Puzzles Database",
            "",
            "SQLite Database Files (*.db);;All Files (*)",
            options=options,
        )
        if file_path:
            if self.db.load_lichess_db(file_path):
                self.update_theme_combo()
                self.update_status_label(
                    f"Lichess database loaded successfully: {os.path.basename(file_path)}",
                    "success",
                )
                self.query_lichess_puzzle()
            else:
                from PyQt5.QtWidgets import QMessageBox
                QMessageBox.critical(
                    self,
                    "Invalid Database",
                    "The selected file is not a valid chess puzzles database.\n"
                    "It must contain 'puzzles' and 'themes' tables.",
                )
                self.update_status_label("Invalid Lichess database.", "error")

    def select_pgn_file(self):
        options = QFileDialog.Options()
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select PGN File",
            "",
            "PGN Files (*.pgn);;All Files (*)",
            options=options,
        )
        if file_path:
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    text = f.read()
                self.pgn_input.setPlainText(text)
                self.load_pgn()
            except Exception as e:
                self.update_status_label(f"Error reading PGN file: {str(e)}", "error")

    def select_json_file(self):
        options = QFileDialog.Options()
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select JSON File",
            "",
            "JSON Files (*.json);;All Files (*)",
            options=options,
        )
        if file_path:
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    text = f.read()
                self.json_input.setPlainText(text)
                self.load_json()
            except Exception as e:
                self.update_status_label(f"Error reading JSON file: {str(e)}", "error")

    def toggle_run_history_visibility(self, visible):
        self.run_history_group.setVisible(visible)

    def update_theme_combo(self):
        self.theme_combo.clear()
        self.theme_combo.addItem("Any Theme")
        themes = self.db.get_themes()
        self.theme_combo.addItems(themes)

    def closeEvent(self, event):
        # Safe closing of DB connections on shutdown
        try:
            self.db.close()
        except Exception:
            pass
        super().closeEvent(event)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = PuzzleSolveApp()
    window.show()
    sys.exit(app.exec_())

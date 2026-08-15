#!/usr/bin/env python3
import os
import sys
import sqlite3
import csv
import urllib.request
import argparse
import io

# Attempt to import zstandard, auto-installing if missing
try:
    import zstandard as zstd
except ImportError:
    print("Required library 'zstandard' is missing. Attempting to install it...")
    try:
        import subprocess
        subprocess.run([sys.executable, "-m", "pip", "install", "zstandard"], check=True)
        import zstandard as zstd
        print("'zstandard' library installed successfully.")
    except Exception as e:
        print(f"Error: Could not install 'zstandard' automatically. Please run: pip install zstandard and try again. Details: {e}")
        sys.exit(1)


def download_file(url, dest_path):
    print(f"Downloading {url} to {dest_path}...")
    
    # Simple console progress indicator
    def reporthook(blocknum, blocksize, totalsize):
        readsofar = blocknum * blocksize
        if totalsize > 0:
            percent = min(100, readsofar * 100 / totalsize)
            sys.stdout.write(f"\rProgress: {percent:.1f}% ({readsofar / (1024*1024):.1f} MB of {totalsize / (1024*1024):.1f} MB)")
        else:
            sys.stdout.write(f"\rProgress: {readsofar / (1024*1024):.1f} MB downloaded")
        sys.stdout.flush()

    urllib.request.urlretrieve(url, dest_path, reporthook)
    print("\nDownload complete.")


def import_puzzles(db_path, zst_path, limit=None):
    # Ensure directories exist
    db_dir = os.path.dirname(db_path)
    if db_dir and not os.path.exists(db_dir):
        os.makedirs(db_dir, exist_ok=True)
        
    print(f"Opening database: {db_path}")
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    # Create tables
    cur.execute("""
        CREATE TABLE IF NOT EXISTS themes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            theme TEXT UNIQUE
        );
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS puzzles (
            PuzzleId TEXT PRIMARY KEY,
            FEN TEXT,
            Moves TEXT,
            Rating INTEGER,
            Themes TEXT
        );
    """)
    cur.execute("CREATE INDEX IF NOT EXISTS idx_puzzles_rating ON puzzles(Rating);")
    conn.commit()

    # Load themes into cache
    cur.execute("SELECT id, theme FROM themes")
    theme_to_id = {row[1]: row[0] for row in cur.fetchall()}

    print(f"Loaded {len(theme_to_id)} existing themes from database.")

    # Decompress and parse
    print(f"Reading from {zst_path}...")
    
    # Initialize Zstandard decompressor
    dctx = zstd.ZstdDecompressor()
    
    # Batch insertion list
    puzzles_batch = []
    
    count = 0
    
    # Open the file and stream decompression
    with open(zst_path, 'rb') as fh:
        # Create a read stream
        reader = dctx.stream_reader(fh)
        # Wrap in a text wrapper for robust line ending & decoding handling
        text_stream = io.TextIOWrapper(reader, encoding='utf-8')
        
        csv_reader = csv.reader(text_stream)
        
        # Read header row
        try:
            header = next(csv_reader)
            # Schema: PuzzleId,FEN,Moves,Rating,RatingDeviation,Popularity,NbPlays,Themes,GameUrl,OpeningTags
            puzzle_id_idx = header.index("PuzzleId")
            fen_idx = header.index("FEN")
            moves_idx = header.index("Moves")
            rating_idx = header.index("Rating")
            themes_idx = header.index("Themes")
        except (StopIteration, ValueError) as e:
            print("Error: Invalid CSV format in decompressed stream.")
            conn.close()
            return

        for row in csv_reader:
            if not row:
                continue
                
            puzzle_id = row[puzzle_id_idx]
            fen = row[fen_idx]
            moves = row[moves_idx]
            rating = int(row[rating_idx])
            raw_themes = row[themes_idx].strip()
            
            # Map theme names to IDs
            theme_ids = []
            if raw_themes:
                for theme_name in raw_themes.split():
                    if theme_name not in theme_to_id:
                        # Insert new theme immediately
                        cur.execute("INSERT OR IGNORE INTO themes (theme) VALUES (?)", (theme_name,))
                        cur.execute("SELECT id FROM themes WHERE theme = ?", (theme_name,))
                        theme_id = cur.fetchone()[0]
                        theme_to_id[theme_name] = theme_id
                    theme_ids.append(str(theme_to_id[theme_name]))
            
            mapped_themes_str = " ".join(theme_ids)
            
            puzzles_batch.append((puzzle_id, fen, moves, rating, mapped_themes_str))
            count += 1
            
            if count % 50000 == 0:
                cur.executemany("""
                    INSERT OR REPLACE INTO puzzles (PuzzleId, FEN, Moves, Rating, Themes)
                    VALUES (?, ?, ?, ?, ?)
                """, puzzles_batch)
                conn.commit()
                puzzles_batch = []
                print(f"Imported {count} puzzles...")
                
            if limit and count >= limit:
                break
                
        # Insert remaining puzzles
        if puzzles_batch:
            cur.executemany("""
                INSERT OR REPLACE INTO puzzles (PuzzleId, FEN, Moves, Rating, Themes)
                VALUES (?, ?, ?, ?, ?)
            """, puzzles_batch)
            conn.commit()
            
    print(f"Import process finished. Total puzzles imported: {count}")
    conn.close()


def main():
    parser = argparse.ArgumentParser(description="Download and import Lichess puzzles to SQLite database.")
    parser.add_argument(
        "--db-path",
        default="data/lichess_puzzles.db",
        help="Path to target SQLite database file (default: data/lichess_puzzles.db)"
    )
    parser.add_argument(
        "--zst-path",
        default="data/lichess_db_puzzle.csv.zst",
        help="Path to download/read lichess_db_puzzle.csv.zst (default: data/lichess_db_puzzle.csv.zst)"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of puzzles to import (default: import all)"
    )
    parser.add_argument(
        "--redownload",
        action="store_true",
        help="Force redownloading the puzzles archive even if it already exists"
    )
    
    args = parser.parse_args()
    
    # Check if download is needed
    if args.redownload or not os.path.exists(args.zst_path):
        # Ensure download directory exists
        zst_dir = os.path.dirname(args.zst_path)
        if zst_dir and not os.path.exists(zst_dir):
            os.makedirs(zst_dir, exist_ok=True)
            
        url = "https://database.lichess.org/lichess_db_puzzle.csv.zst"
        try:
            download_file(url, args.zst_path)
        except Exception as e:
            print(f"Error downloading file: {e}")
            sys.exit(1)
    else:
        print(f"Using existing archive: {args.zst_path}")
        
    try:
        import_puzzles(args.db_path, args.zst_path, args.limit)
    except Exception as e:
        print(f"Error during import: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()

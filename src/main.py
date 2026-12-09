# Punto de entrada legacy: delega todo en run_todo.py (único orquestador)
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

import run_todo


# Llama al orquestador único; --solo-46 lo interpreta run_todo
def main():
    run_todo.main()


if __name__ == "__main__":
    main()

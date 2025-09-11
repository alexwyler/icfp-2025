from z3 import And, Distinct, Int, Solver, sat


def solve_sudoku(inputs: list[list[int]]) -> list[list[int]] | None:

    z3_variables = [[Int(f"x_{r}_{c}") for c in range(9)] for r in range(9)]

    solver = Solver()
    # 1-9
    for r in range(9):
        for c in range(9):
            solver.add(And(1 <= z3_variables[r][c], z3_variables[r][c] <= 9))

    # Input
    for r in range(9):
        for c in range(9):
            if input_grid[r][c] != 0:
                solver.add(z3_variables[r][c] == input_grid[r][c])

    # Rows
    for r in range(9):
        solver.add(Distinct(z3_variables[r]))

    # Columns
    for c in range(9):
        solver.add(Distinct([z3_variables[r][c] for r in range(9)]))

    # 3x3 blocks
    for block_r in range(0, 9, 3):
        for block_c in range(0, 9, 3):
            block = [
                z3_variables[r][c]
                for r in range(block_r, block_r + 3)
                for c in range(block_c, block_c + 3)
            ]
            solver.add(Distinct(block))

    # Solve
    if solver.check() != sat:
        return None

    model = solver.model()
    return [[model.evaluate(z3_variables[r][c]).as_long() for c in range(9)] for r in range(9)]


def print_grid(grid):
    for r in range(9):
        print(" ".join(str(grid[r][c]) for c in range(9)))


if __name__ == "__main__":
    puzzle = [
        "530070000",
        "600195000",
        "098000060",
        "800060003",
        "400803001",
        "700020006",
        "060000280",
        "000419005",
        "000080079",
    ]
    input_grid = [[int(digit) if digit.isdigit() else 0 for digit in row] for row in puzzle]
    print("Input:")
    print_grid(input_grid)

    solution = solve_sudoku(input_grid)
    if solution is None:
        print("No solution found.")
    else:
        print("Solved grid:")
        print_grid(solution)

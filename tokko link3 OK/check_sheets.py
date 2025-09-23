import pandas as pd
import openpyxl

# Intentar con pandas
print("=== Usando pandas ===")
xls = pd.ExcelFile('link3.xlsx')
print("Hojas encontradas con pandas:", xls.sheet_names)

# Intentar con openpyxl
print("\n=== Usando openpyxl ===")
wb = openpyxl.load_workbook('link3.xlsx', data_only=True)
print("Hojas encontradas con openpyxl:", wb.sheetnames)

# Mostrar contenido de cada hoja
for sheet_name in wb.sheetnames:
    print(f"\nContenido de la hoja: {sheet_name}")
    sheet = wb[sheet_name]
    # Mostrar las primeras celdas de la primera fila
    for cell in list(sheet.rows)[0][:5]:  # Primeras 5 celdas de la primera fila
        print(f"{cell.coordinate}: {cell.value}", end=", ")
    print() 

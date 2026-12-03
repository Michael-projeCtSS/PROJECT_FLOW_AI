"""Sprint 12 / ETAP J: workbooks like the ones really kept in an engineering office (synthetic) — title rows, blank rows,
merged cells, several sheets, Polish and English headers, long texts, dates, decimal commas, leading zeros, duplicates,
formulas, missing and new columns, large files. A supported file gives the right values; an unsupported structure gives
an understandable message with a way out — never a traceback and never a silently changed value."""
import io
from datetime import date, datetime

import openpyxl
import pytest

from project_flow import connect
from project_flow.core import InputError  # noqa: F401  (the messages must not show its codes alone)
from project_flow.web.i18n import error_text


def book(rows, sheet='Lista', merge=(), formats=None, extra=None):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet
    for r, row in enumerate(rows, 1):
        for c, value in enumerate(row, 1):
            if value is not None:
                ws.cell(r, c, value)
    for ref in merge:
        ws.merge_cells(ref)
    for ref, fmt in (formats or {}).items():
        ws[ref].number_format = fmt
    for name, content in (extra or {}).items():
        other = wb.create_sheet(name)
        for row in content:
            other.append(row)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def config(p, **chosen):
    columns = {c['header']: chosen.get(c['header'], c['field']) for c in p['columns']}
    return connect.validate_config(connect.config_from_proposal(p, columns, p['key']), {'Equipment': 'Equipment', 'Material': 'Materials', 'IOPoint': 'IO List',
                                                                                         'Document': 'Documents'}[p['kind']])


def import_(raw, stype):
    p = connect.propose(raw, stype)
    return p, *connect.parse(raw, config(p))


MAT = ['Indeks', 'Opis', 'Ilość', 'Status', 'ETA']


def test_title_rows_blank_rows_and_a_late_header():
    rows = [['Zestawienie materiałów'], ['Projekt: WTP-P1'], [], [], *[[f'uwaga {i}'] for i in range(14)], [], MAT,
            ['M-1', 'Falownik', 2, 'zamówione', '2026-12-14'], [], [], ['M-2', 'Panel', 1, 'dostarczone', '2026-11-28']]
    p, entities, errors = import_(book(rows), 'Materials')
    assert p['header_row'] == 20 and p['detected'] and not errors
    assert [e[1] for e in entities] == ['M-1', 'M-2'] and entities[0][3]['status'] == 'ORDERED'


def test_several_sheets_choose_the_one_with_the_list():
    raw = book([['Nieistotne'], ['tekst']], sheet='Okładka', extra={'Materiały': [MAT, ['M-1', 'Falownik', 2, 'zamówione', '2026-12-14']], 'Notatki': [['x']]})
    p, entities, errors = import_(raw, 'Materials')
    assert p['sheet'] == 'Materiały' and len(entities) == 1 and not errors


def test_leading_zeros_of_a_text_and_of_a_number_format_are_kept():
    """Excel often keeps 004712 as the NUMBER 4712 with the format 000000 — the identifier on the screen is 004712."""
    raw = book([MAT, ['004711', 'Tekst', 1, 'zamówione', None], [4712, 'Liczba z formatem', 5, 'zamówione', None], [4713, 'Liczba', 7, 'zamówione', None]],
               formats={'A3': '000000', 'C3': '00'})
    _, entities, errors = import_(raw, 'Materials')
    assert not errors and [e[1] for e in entities] == ['004711', '004712', '4713']
    assert entities[1][3]['quantity'] == '5'  # a quantity stays a number whatever its display format


def test_headers_with_line_breaks_and_double_spaces():
    raw = book([['Oznaczenie\nurządzenia', 'Nazwa  urządzenia', 'Szafa'], ['FT-201', 'Przepływomierz', 'SZ-01']])
    p = connect.propose(raw, 'Equipment')
    assert [c['header'] for c in p['columns']] == ['Oznaczenie urządzenia', 'Nazwa urządzenia', 'Szafa']
    chosen = {'Oznaczenie urządzenia': 'tag', 'Nazwa urządzenia': 'name', 'Szafa': 'cabinet'}
    cfg = connect.validate_config(connect.config_from_proposal(p, chosen, 'tag'), 'Equipment')
    entities, errors = connect.parse(raw, cfg)
    assert not errors and entities[0][3] == {'tag': 'FT-201', 'name': 'Przepływomierz', 'cabinet': 'SZ-01'}
    old = {**cfg, 'columns': {'Oznaczenie\nurządzenia': cfg['columns']['Oznaczenie urządzenia'], 'Szafa': cfg['columns']['Szafa']}}
    assert connect.parse(raw, old)[0][0][1] == 'FT-201'  # a mapping approved before the normalisation still works


def test_decimal_commas_thousands_and_non_breaking_spaces():
    raw = book([MAT, ['M-1', 'a', '12,5', 'zamówione', None], ['M-2', 'b', '1 234,50', 'zamówione', None], ['M-3', 'c', '1 234', 'zamówione', None],
                ['M-4', 'd', 0, 'zamówione', None], ['M-5', 'e', 2.5, 'zamówione', None]])
    _, entities, errors = import_(raw, 'Materials')
    assert not errors and [e[3].get('quantity') for e in entities] == ['12.5', '1234.50', '1234', '0', '2.5']


@pytest.mark.parametrize('value', ['nan', 'inf', 'NaN', '-inf', '1,2,3', 'dwa'])
def test_text_that_is_not_a_number_is_an_error_not_a_value(value):
    p = connect.propose(book([MAT, ['M-1', 'a', value, 'zamówione', None]]), 'Materials')
    _, errors = connect.parse(book([MAT, ['M-1', 'a', value, 'zamówione', None]]), config(p))
    assert len(errors) == 1 and errors[0]['row'] == 2 and 'Ilość' in errors[0]['errors'][0] and 'liczb' in errors[0]['errors'][0]


def test_dates_of_excel_polish_and_iso_text():
    raw = book([MAT, ['M-1', 'a', 1, 'zamówione', datetime(2026, 12, 14, 8, 30)], ['M-2', 'b', 1, 'zamówione', date(2026, 12, 15)],
                ['M-3', 'c', 1, 'zamówione', '16.12.2026'], ['M-4', 'd', 1, 'zamówione', '2026-12-17']])
    _, entities, errors = import_(raw, 'Materials')
    assert not errors and [e[3]['eta'] for e in entities] == ['2026-12-14', '2026-12-15', '2026-12-16', '2026-12-17']


@pytest.mark.parametrize('value', ['12/01/2026', '31.02.2026', 'grudzień', 'tydzień 50'])
def test_an_ambiguous_or_wrong_date_is_explained(value):
    raw = book([MAT, ['M-1', 'a', 1, 'zamówione', value]])
    _, _, errors = import_(raw, 'Materials')
    assert len(errors) == 1 and 'ETA' in errors[0]['errors'][0] and 'RRRR-MM-DD' in errors[0]['errors'][0]


def test_duplicates_and_missing_identifiers_name_their_rows():
    raw = book([MAT, ['M-1', 'a', 1, 'zamówione', None], ['M-1', 'b', 1, 'zamówione', None], [None, 'c', 1, 'zamówione', None]])
    _, entities, errors = import_(raw, 'Materials')
    assert len(entities) == 1 and [(e['row'], e['errors'][0][:12]) for e in errors] == [(3, 'duplikat ide'), (4, 'Indeks: pole')] or \
        (errors[0]['row'], errors[1]['row']) == (3, 4) and 'M-1' in errors[0]['errors'][0] and 'wierszu 2' in errors[0]['errors'][0]


def test_formulas_and_error_cells_are_refused_with_a_way_out():
    for bad in ('=A1*2', '#N/A'):
        raw = book([MAT, ['M-1', 'a', bad, 'zamówione', None]])
        with pytest.raises(connect.ConnectError) as e:
            connect.preview_table(raw, 'Lista', 1)
        assert 'Wiersz 2' in str(e.value) and 'kolumna C' in str(e.value) and 'wartości' in str(e.value)


def test_merged_cells_in_the_data_are_reported_never_silently_empty():
    raw = book([['Oznaczenie', 'Nazwa', 'Szafa'], ['FT-1', 'a', 'SZ-01'], ['FT-2', 'b', None], ['FT-3', 'c', None], ['FT-4', 'd', 'SZ-02']], merge=['C2:C4'])
    p, entities, _ = import_(raw, 'Equipment')
    notes = connect.structure_notes(raw, config(p))
    assert any('C2:C4' in n and 'scalon' in n.lower() for n in notes), notes
    title = book([['Lista urządzeń', None, None], ['Oznaczenie', 'Nazwa', 'Szafa'], ['FT-1', 'a', 'SZ-01']], merge=['A1:C1'])
    assert connect.structure_notes(title, config(connect.propose(title, 'Equipment'))) == []  # a merged title is no problem


def test_new_columns_after_an_update_are_named():
    old = book([['Oznaczenie', 'Nazwa', 'Szafa'], ['FT-1', 'a', 'SZ-01']])
    cfg = config(connect.propose(old, 'Equipment'))
    new = book([['Oznaczenie', 'Nazwa', 'Szafa', 'Numer seryjny'], ['FT-1', 'a', 'SZ-01', 'SN-1']])
    assert any('Numer seryjny' in n for n in connect.structure_notes(new, cfg))


def test_missing_columns_and_sheets_are_named():
    cfg = config(connect.propose(book([['Oznaczenie', 'Nazwa', 'Szafa'], ['FT-1', 'a', 'SZ-01']]), 'Equipment'))
    with pytest.raises(connect.ConnectError, match='Szafa'):
        connect.parse(book([['Oznaczenie', 'Nazwa'], ['FT-1', 'a']]), cfg)
    with pytest.raises(connect.ConnectError, match='arkusz'):
        connect.parse(book([['Oznaczenie', 'Nazwa', 'Szafa'], ['FT-1', 'a', 'SZ-01']], sheet='Inny'), cfg)


def test_repeated_headers_and_unknown_statuses_are_explained():
    with pytest.raises(connect.ConnectError, match='Powtórzone nagłówki'):
        connect.preview_table(book([['TAG', 'Opis', 'opis'], ['a', 'b', 'c']]), 'Lista', 1)
    raw = book([MAT, ['M-1', 'a', 1, 'w drodze z magazynu', None]])
    _, _, errors = import_(raw, 'Materials')
    assert 'w drodze z magazynu' in errors[0]['errors'][0] and 'Zamówione' in errors[0]['errors'][0]


def test_long_descriptions_and_polish_letters_survive():
    text = 'Przepływomierz elektromagnetyczny ' + 'żółć ' * 400
    _, entities, errors = import_(book([MAT, ['M-1', text, 1, 'zamówione', None]]), 'Materials')
    assert not errors and entities[0][3]['description'] == text.strip()


def test_large_and_broken_files_give_a_message():
    raw = book([MAT, *[[f'M-{i}', 'a', 1, 'zamówione', None] for i in range(10_050)]])
    with pytest.raises(connect.ConnectError, match='10000 wierszy'):
        connect.parse(raw, {'sheet': 'Lista', 'header_row': 1, 'columns': {'Indeks': {'field': 'material_id', 'type': 'text', 'required': True}},
                            'key': 'material_id', 'kind': 'Material', 'status_map': {}})
    for bad in (b'', b'to nie jest skoroszyt', b'PK\x03\x04uszkodzony'):
        with pytest.raises(connect.ConnectError) as e:
            connect.sheets(bad)
        assert 'INVALID_PACKAGE' not in str(e.value).split('(')[0] and 'xlsx' in str(e.value).lower()


def test_every_source_error_code_has_words():
    import re
    from pathlib import Path
    root = Path(connect.__file__).parent
    codes = set()
    for name in ('core.py', 'contract.py', 'source_io.py', 'connect.py'):
        text = (root / name).read_text(encoding='utf-8')
        codes |= set(re.findall(r"(?:InputError|SourceError)\('([A-Z_]{5,})'", text)) | set(re.findall(r"code = '([A-Z_]{5,})'", text))
    codes -= {'INVALID_MAIL', 'UNSUPPORTED_LANGUAGE', 'UNSUPPORTED_OR_AMBIGUOUS_SUBJECT', 'UNAUTHORIZED_OR_UNKNOWN_PROJECT'}  # mail, not sources
    assert len(codes) > 20
    assert [c for c in sorted(codes) if error_text(c) == 'nie udało się odczytać danych'] == []

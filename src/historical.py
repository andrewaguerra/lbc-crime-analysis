"""Parse LBPD annual reporting-district PDFs by physical column position.

Rebuild after downloading the PDFs: python -m src.historical
Requires optional pymupdf. Original PDFs and URLs stay alongside output.
"""
from pathlib import Path
import re
import pandas as pd

COLUMNS = ['murder','manslaughter','rape','robbery','aggravated_assault','residential_burglary','commercial_burglary','auto_burglary','grand_theft','petty_theft','bike_theft','auto_theft','arson','part1','part2','total']
CENTERS = [79,124,169,214,259,304,349,394,439,484,529,574,619,664,709,754]

def parse_report(path):
    import pymupdf
    year=int(path.name[:4]); records=[]; reported=None
    for page in pymupdf.open(path):
        words=page.get_text('words')
        keys=[w for w in words if w[0]<55 and w[1]>80 and (re.fullmatch(r'\d{3}|Unk|SHPD',w[4]) or w[4]==str(year))]
        for key in keys:
            row={c:0 for c in COLUMNS}
            for word in words:
                if word[0]>55 and abs(word[1]-key[1])<2 and re.fullmatch(r'-?\d[\d,]*',word[4]):
                    center=(word[0]+word[2])/2
                    idx=min(range(len(CENTERS)),key=lambda i:abs(center-CENTERS[i]))
                    assert abs(center-CENTERS[idx])<18,(path,word)
                    row[COLUMNS[idx]]=int(word[4].replace(',',''))
            assert sum(row[c] for c in COLUMNS[:13]) == row['part1'],(year,key[4],row)
            assert row['part1']+row['part2']==row['total'],(year,key[4],row)
            if key[4]==str(year): reported=row;continue
            records.append(dict(year=year,district=key[4],**row))
    df=pd.DataFrame(records)
    assert not df.duplicated(['year','district']).any()
    assert reported is not None
    reconciliation=[{'year':year,'field':c,'district_sum':int(df[c].sum()),'printed_total':reported[c],'difference':int(df[c].sum())-reported[c]} for c in COLUMNS]
    pd.DataFrame(reconciliation).to_csv(path.with_suffix('.reconciliation.csv'),index=False)
    return df

if __name__=='__main__':
    root=Path(__file__).resolve().parent.parent/'data/historical'
    df=pd.concat([parse_report(p) for p in sorted(root.glob('*-rd.pdf'))],ignore_index=True)
    df.to_csv(root/'district_annual.csv',index=False)
    print(df.groupby('year').agg(districts=('district','size'),part1=('part1','sum')))

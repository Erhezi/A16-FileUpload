# Wave saving tracking

Notes and to-dos for the SCS Savings views in `PBI.SCSSaving` and the Power BI report that
reads them. The views' scripts are in `sql/`: see the README's
[Savings views](README.md#savings-views) section.

## How savings are spread

Since 2026-12-21, `vw_RealizationPolicy` decides the month each initiative's savings start
counting:

| Initiative | First month counted |
| --- | --- |
| SL5 Date before 2026-10-01 | The month after the SL5 month |
| SL5 Date on or after 2026-10-01 | The SL5 month itself |
| Has a row in `SCSSaving.SpecialRules` | The rule's `[Year]-[Rule Code]`; `Full` counts the whole year |

Savings count for 12 months from that month. `vw_OperationalSavings`,
`vw_OperationalSavings_Stages`, `vw_Median_Months_Raw` and `vw_MainSavings` take the month from
`vw_RealizationPolicy`. Special rules are for one-off exceptions, not for moving a whole month
or quarter.

## Changing how savings are spread

For a future policy change, first consider changing `vw_RealizationPolicy` itself, or merging
the change into it, rather than the views that read it. Keep the column names the same,
because Power BI reads them. After changing a view, update its file in `sql/SCSSaving_views/`.

## To do

- [ ] **2027-01-04: freeze 2026.** After the last Wave load of 2026, copy the 2026 operating
  savings into `SCSSaving.YearlySnapshot2026`, laid out like `YearlySnapshot2025`. Then
  un-comment the `YearlySnapshot2026` block in `vw_MainSavings`, so it reads 2026 from that
  table instead of working it out.

  The views work the year out from today's date, so by then they no longer give 2026 figures:
  on 2027-01-04 `vw_MainSavings` has no 2026 operating rows at all ($27.39M on 2026-12-21).
  Work the snapshot out with the year fixed at 2026. Don't copy it from the live views.

- [ ] **Start of 2027: Power BI labels.** On 2027-01-01 the current year becomes 2027 on its
  own. The columns keep their names: `2026 Realized Saving` then holds current-year savings and
  `2027 Pending Saving` next-year savings. In Power BI, those column labels and some other
  labels on the report need changing by hand. To be revisited then.

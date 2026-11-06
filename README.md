# wkhtmltopdfcupsfilter

wkhtmltopdf based CUPS filter to print rendered HTML files

## Supported attributes and options

Job options are passed with `lp -o Name=Value`. The sections below describe
which settings support job overrides and PPD defaults. Installing the filter
does not modify printer PPDs.

### PageSize

Selects the paper size. Precedence: the job's `PageSize` option, then
`*DefaultPageSize` in the PPD, then `A4` if neither is specified.

Standard formats include A4, Legal, and Letter. For the complete list, see
[Qt paper sizes](https://doc.qt.io/archives/qt-4.8/qprinter.html#PaperSize-enum).

```bash
lp -d PRINTER -o PageSize=A4 document.html
lp -d PRINTER -o PageSize=Custom.80x210mm receipt.html
```

Explicit custom dimensions support decimals, for example `Custom.80.5x210mm`.
Supported units are `mm`, `cm`, `m`, `in`, `ft`, and `pt`; omitted units mean
points.

Named sizes are read from the PPD. The filter uses `PaperDimension` when
available, otherwise extracts `/PageSize[width height]` from the selected
`PageSize` command. PPD dimensions are points and are converted to millimetres.
For example:

```text
*DefaultPageSize: Ticket
*PaperDimension Ticket: "226.8 595.2"
*PageSize Ticket/80mm x 210mm: "<</PageSize[226.8 595.2]>>setpagedevice"
```

Whitespace, decimal dimensions, and additional PostScript dictionary entries
such as `/HWResolution` and `/ImagingBBox` are supported. An unreadable selected
paper size fails the job.

For custom sizes, `AutoHeight` determines whether the configured height is used
or calculated from the content. Standard office formats retain their fixed size.

### ColorDevice

Reads the printer's color capability from the PPD:

```text
*ColorDevice: False
```

`False` enables wkhtmltopdf's grayscale mode (`-g`). If the attribute is absent,
the filter assumes color support. This is a PPD attribute: the filter does not
read a `ColorDevice` job option or a `DefaultColorDevice` attribute.

### AutoHeight

`AutoHeight=True` calculates the height of custom receipt sizes
from their rendered content. `AutoHeight=False` (the default) skips measurement and renders
once using both the width and height selected by `PageSize`. Standard office
formats keep their fixed size in either mode. Values are case-insensitive
`True` or `False`; invalid values fail the job.

```bash
lp -d PRINTER -o PageSize=Custom.80x210mm -o AutoHeight=False receipt.html
```

Add this option to the printer's PPD to expose it in printer settings and give
it a printer-specific default. The empty PostScript strings are intentional:
the HTML filter handles the option.

```text
*OpenUI *AutoHeight/Automatic receipt height: Boolean
*OrderDependency: 10 AnySetup *AutoHeight
*DefaultAutoHeight: False
*AutoHeight True/Enabled: ""
*AutoHeight False/Disabled: ""
*CloseUI: *AutoHeight
```

Once the option is declared in the queue's PPD, set its default with:

```bash
sudo lpadmin -p PRINTER -o AutoHeight=False
```

Precedence: explicit job option, then `*DefaultAutoHeight` in the PPD, then
`False` to avoid measurement unless explicitly enabled. A job can override a disabled
printer default with `-o AutoHeight=True`. Installing this filter does not
modify printer PPDs; add the declaration to each applicable printer's PPD.

#### Height calculation

The filter reads the HTML once into a temporary file and runs wkhtmltopdf twice.
The Bash function `calculateReceiptHeight()` encapsulates the probe rendering
and Ghostscript measurement:

1. Render one copy on a 3000 mm probe page. A small mark after the final HTML block
   includes trailing CSS margins. Ghostscript's `bbox` device measures the extent
   of that rendered page, avoiding pre-print DOM and smart-shrinking differences.
2. Render the requested copies at the calculated height, without the mark. Send
   the final PDF to stdout only after rendering succeeds.

Both passes retain the same width, grayscale/color settings, and 10 mm margins.
The calculated height includes a 1 mm tolerance. The temporary files are removed
on exit, and invalid or multi-page measurements fail without sending the probe
to CUPS. Ghostscript is already used by `gstoraster`; no PDF editing library is
needed. The routine is intended for receipt templates whose layout does not
change with page height. Receipts reaching the 3000 mm probe limit are rejected.

HTML is supplied to wkhtmltopdf through stdin; relative/local resources retain
its normal restrictions. The content must remain stable between both passes.

## Installation

Requires Bash, awk, bc, wkhtmltopdf, Ghostscript (`gs`), mktemp, and CUPS. From this repository:

```bash
sudo ./install.sh
```

The installer copies the filter to `/usr/lib/cups/filter/wkhtmltopdfcupsfilter`
with root ownership and executable permissions, replaces
`/etc/cups/wkhtmltopdf.convs`, backs up previous files under `/var/backups`, and
restarts CUPS.

The conversions installed are:

```text
text/html application/pdf 0 wkhtmltopdfcupsfilter
application/pdf application/vnd.cups-raster 0 gstoraster
```

Cost **0** gives rendered HTML priority over the standard HTML-to-plain-text
conversion (cost 100). The old PDF-to-PostScript rule is removed from this
package's conversion file. The direct PDF-to-raster route avoids cups-filters 2's
`universal` treating the converted PDF as the original `text/html` and printing
its bytes as text. This route applies to all raster printers on this CUPS server.
Other packages' MIME rules are left in place.

For a different CUPS layout, pass `FILTER_DIR` and `CONVERSIONS_DIR` explicitly:

```bash
sudo env FILTER_DIR=/usr/libexec/cups/filter CONVERSIONS_DIR=/etc/cups ./install.sh
```

Use `--no-restart` to restart CUPS separately. To inspect an installation without
changing the system or requiring root:

```bash
DESTDIR=/tmp/wkhtmltopdfcupsfilter-staging ./install.sh
```

## Verification

Run the regression tests without a printer:

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

The tests exercise PPD dimensions, additional PostScript dictionary entries,
decimal/custom sizes, input preservation, invalid paper sizes, two-pass height calculation, final-render failures, temporary-file cleanup, and repeated
staged installation with backups. They require Python 3 plus the filter's shell
utilities, and replace wkhtmltopdf and gs with deterministic capture/measurement commands.

For fixed office formats the final `| cat` is intentional: Qt reopens `/dev/stdout`, whereas CUPS can
provide a pipe that the filter can write through its inherited descriptor but
cannot reopen. Removing that intermediate pipe produces
`QPainter::begin(): Returned false` and an empty PDF. `pipefail` preserves
wkhtmltopdf failures across the pipeline.

For dynamic receipts, wkhtmltopdf writes into a filter-owned temporary file and
`cat` copies the finished PDF to the inherited CUPS descriptor. The probe is never
sent to stdout.

No raster filter or size-option changes were needed on the tested P3L setup.
On November 4, 2026, the user confirmed that test P3L-19 (an 80.1 x 84.9 mm PDF)
printed completely with the correct ticket length. Local integration checks also
covered 30 items on a single 524 mm page, stdin, explicit custom sizes, two copies,
standard A4, and invalid size options.

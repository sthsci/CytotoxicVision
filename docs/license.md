# License decision for the editor preview

**Recommendation: retain MIT for this release.** The repository and the imported
editor project already use MIT. It gives researchers a familiar, permissive
license and supports reuse across Python, notebook and desktop workflows.
The [MIT text](https://opensource.org/license/mit) permits commercial use and
incorporation into proprietary products, provided its notice is retained.

MIT + NO CLAUDE, sometimes labeled MITNC-1.0, adds an organization-specific
restriction. It is not the same as a general noncommercial license. Its exclusion
conflicts with the [Open Source Definition's prohibition on discrimination against
persons or groups](https://opensource.org/osd). Such a release should be called
source-available, not OSI open source. This preview does not adopt that restriction.

If the main objective is to keep distributed modifications available, evaluate
GPLv3 for future contributions. If modified network services should also offer
their corresponding source to users, consider AGPLv3; the GNU project explains
that distinction in its [AGPL guidance](https://www.gnu.org/licenses/why-affero-gpl.html).
Neither license can exclude a specific organization while preserving those open
source freedoms. Copyleft also does not require publication of every private change.

A later change requires a review of contributor rights, dependency compatibility
and the intended distribution model. Previously distributed MIT versions remain
available under MIT. No assumptions about any company's intentions are needed
to make this project's licensing choice.

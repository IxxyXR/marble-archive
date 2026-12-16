from pathlib import Path
import statistics
# Anonymous byte sizes from the 39-world pilot
sample=[68764454, 30676827, 30697779, 30040048, 30379667, 29677008, 29683649, 29611924, 31032952, 30436901, 70142440, 26608559, 29223571, 30859100, 67944330, 28825140, 29590160, 29217631, 28532692, 30239546, 29402358, 29925196, 29125737, 29355465, 29856450, 24867029, 68736687, 28723314, 68721632, 29228305, 67606175, 29785240, 29760579, 51960603, 67594920, 30676768, 36992426, 30573181, 32092278]
mean=statistics.mean(sample)
def report(db,stamp,t,token,api=False):
 n,old=db.execute('select count(*),min(created) from worlds').fetchone()
 done=api and not token
 lines=[f'{"End of feed reached" if done else "Partial catalogue"} as of {stamp(t)}',f'{n:,} unique public worlds catalogued back to {stamp(old)}.',f'Estimated full-resolution SPZ storage for these records: {mean*n/1e9:,.1f} GB ({mean*n/1e12:.3f} TB).']
 if api:
  pages,added=db.execute('select count(*),coalesce(sum(added),0) from api_pages').fetchone()
  lines.append(f'Public API-generated worlds: {pages:,} pages, {added:,} new worlds.')
 elif not token:lines.append('Main feed complete. Public API-generated worlds pending.')
 if n<25050:lines.append(f'Separate search reached position 25,050. At the sample mean those positions would take {mean*25050/1e9:.1f} GB.')
 lines += ['', f'Based on {len(sample)} full-resolution file sizes sampled in October to December 2026. Mean {mean/1e6:.2f} MB, median {statistics.median(sample)/1e6:.2f} MB. Older worlds may differ.', 'One SPZ per world. Decimal units. Excludes panoramas, previews, meshes, backups, private worlds.', 'CSV and compressed JSON Lines snapshots refresh every 500 entries and at the end of the feed.']
 Path('outputs/Catalogue-status.txt').write_text('\n'.join(lines),encoding='utf8')

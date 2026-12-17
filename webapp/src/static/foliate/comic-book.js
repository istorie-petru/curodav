export const makeComicBook = async ({ entries, loadText, loadBlob, getSize }, file) => {
    const cache = new Map()
    const urls = new Map()
    const load = async name => {
        if (cache.has(name)) return cache.get(name)
        const src = URL.createObjectURL(await loadBlob(name))
        const page = URL.createObjectURL(
            new Blob([`<!DOCTYPE html><html><head><meta charset="utf-8"></head><body style="margin: 0"><img src="${src}"></body></html>`], { type: 'text/html' }))
        urls.set(name, [src, page])
        cache.set(name, page)
        return page
    }
    const unload = name => {
        urls.get(name)?.forEach?.(url => URL.revokeObjectURL(url))
        urls.delete(name)
        cache.delete(name)
    }

    const exts = ['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.svg', '.jxl', '.avif']
    const files = entries
        .map(entry => entry.filename)
        .filter(name => exts.some(ext => name.toLowerCase().endsWith(ext))) // Curodav: .JPG pages count too
        .sort(new Intl.Collator([], { numeric: true }).compare)
    if (!files.length) throw new Error('No supported image files in archive')

    const book = {}
    book.getCover = () => loadBlob(files[0])
    book.metadata = { title: file.name }
    book.sections = files.map(name => ({
        id: name,
        load: () => load(name),
        unload: () => unload(name),
        size: getSize(name),
    }))
    book.toc = (await chaptersToc(entries, loadText, files)) ?? files.map(name => ({ label: name, href: name }))
    book.rendition = { layout: 'pre-paginated' }
    book.resolveHref = href => ({ index: book.sections.findIndex(s => s.id === href) })
    book.splitTOCHref = href => [href, null]
    book.getTOCFragment = doc => doc.documentElement
    book.destroy = () => {
        for (const arr of urls.values())
            for (const url of arr) URL.revokeObjectURL(url)
    }
    return book
}

// Curodav: a manga joined from its chapter files (src/manga_folder.py) names its chapters in curodav-contents.json, each a
// folder of pages; the contents list them under their volumes, the chapters no volume holds yet at the end.
const chaptersToc = async (entries, loadText, files) => {
    if (!loadText || !entries.some(entry => entry.filename === 'curodav-contents.json')) return null
    let rows
    try { rows = JSON.parse(await loadText('curodav-contents.json')).chapters } catch { return null }
    if (!Array.isArray(rows) || !rows.length) return null
    const t = (text, values) => (globalThis.t ? globalThis.t(text, values) : text.replace(/%\((\w+)\)s/g, (_, k) => values?.[k] ?? ''))
    const chapters = rows.map(row => {
        const href = files.find(name => name.startsWith(row.dir + '/'))
        if (!href) return null
        const head = row.number ? t('Chapter %(n)s', { n: row.number }) : t('Chapter')
        return { label: row.title ? `${head} · ${row.title}` : head, href, volume: row.volume || '' }
    }).filter(Boolean)
    if (!chapters.some(c => c.volume)) return chapters.map(({ label, href }) => ({ label, href }))
    const groups = []
    for (const c of chapters) {
        const label = c.volume ? t('Volume %(n)s', { n: c.volume }) : t('Not in a volume yet')
        let group = groups.find(g => g.label === label)
        if (!group) groups.push(group = { label, href: c.href, subitems: [] })
        group.subitems.push({ label: c.label, href: c.href })
    }
    return groups
}

export default function PageHeader({ title }: { title: string }) {
  return <div className="page-header">
    <div className="page-header-band" aria-hidden="true" />
    <h1 className="page-title">{title}</h1>
  </div>
}

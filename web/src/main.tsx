import {DocZeitBrand} from './DocZeitBrand';
import {AppSettings} from './AppSettings';
import {t,useLanguage,LanguageSwitch} from './i18n';
import {IntakeWorklist,IntakeCoding} from './Intake';
import {createRoot} from 'react-dom/client';
import {createBrowserRouter, Link, Navigate, Outlet, RouterProvider, useNavigate} from 'react-router';
import {AuthProvider, Login, RequireSession, useAuth} from './Auth';
import {CapturePages} from './CapturePages';
import {Done} from './Done';
import {ItemEditor} from './ItemEditor';
import {MfaPreview, Submitted} from './MfaPreview';
import {Overview} from './Overview';
import {CaptureCaseLayout} from './CaptureCaseLayout';
import {Processing} from './Processing';
import {Summary} from './Summary';
import {WorkstationChart, WorkstationLayout, WorkstationPatients} from './Workstation';
import {CaseList, Home, PatientSearch, ReviewQueue} from './Screens';
import {Icon} from './Icon';
import './style.css';

function AppLayout() {useLanguage();
  const {user, logout} = useAuth();
  const navigate = useNavigate();
  async function signOut() {
    await logout();
    navigate('/login', {replace: true});
  }
  return <div className="min-h-screen pb-20 md:pb-0">
    <header className="scanner-header border-b bg-white">
      <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-4 px-4 py-4 sm:px-5">
        <div className="flex w-full items-center justify-between md:w-auto md:gap-3"><Link className="text-xl font-bold no-underline" to="/home" aria-label="DocZeit home"><DocZeitBrand compact/></Link><AppSettings/></div>
        <div className="flex flex-wrap items-center justify-end gap-3"><LanguageSwitch/>
          <div className="text-right text-sm"><span className="block font-semibold">{user?.display_name}</span><span className="chip mt-1 bg-teal-50 text-clinical">{user?.role === 'mfa' ? t("Medical assistant") : t("Physician")}</span></div>
          <button className="secondary px-4" onClick={() => void signOut()}>{t("Log out")}</button>
        </div>
        <nav className="hidden w-full gap-5 border-t pt-3 text-sm md:flex">
          <Link to="/home">{t("Home")}</Link><Link to="/scan/patient">{t("Scan")}</Link><Link to="/drafts">{t("My drafts")}</Link>
          {user?.role === 'physician' && <><Link to="/queue">{t("Review queue")}</Link><Link to="/workstation">{t("Workstation")}</Link></>}
          <Link to="/transfers">{t("Transfers")}</Link>
        </nav>
      </div>
    </header>
    <main className="mx-auto max-w-5xl space-y-6 p-4 sm:p-5"><Outlet/></main>
    <nav className={`mobile-nav fixed inset-x-0 bottom-0 z-20 grid ${user?.role === 'physician' ? "grid-cols-4" : "grid-cols-3"} border-t bg-white px-2 pb-[max(.5rem,env(safe-area-inset-bottom))] pt-2 text-center text-xs md:hidden`} aria-label={t("Main navigation")}>
      <Link className="touch-link justify-center" to="/home"><Icon name="home"/>{t("Home")}</Link><Link className="touch-link justify-center" to="/scan/patient"><Icon name="camera"/>{t("Scan")}</Link>
      {user?.role === 'physician' && <Link className="touch-link justify-center" to="/queue"><Icon name="source"/>{t("Queue")}</Link>}
      <Link className="touch-link justify-center" to="/transfers"><Icon name="arrow"/>{t("Transfers")}</Link>
    </nav>
  </div>;
}

function ReviewScreen() {useLanguage();
  const {user} = useAuth();
  return user?.role === 'mfa' ? <MfaPreview/> : <Overview/>;
}

const router = createBrowserRouter([
  {path: '/login', element: <Login/>},
  {
    element: <RequireSession/>,
    children: [
      {path: 'workstation/login', element: <Navigate to="/login?next=%2Fworkstation" replace/>},
      {path: 'workstation', element: <RequireSession coding/>, children: [{element: <WorkstationLayout/>, children: [
        {index: true, element: <WorkstationPatients/>},
        {path:'intake',element:<IntakeWorklist/>},
        {path:'intake/:taskId',element:<IntakeCoding/>},
        {path: 'patients/:pid', element: <WorkstationChart/>},
        {path: '*', element: <Navigate to="/workstation" replace/>},
      ]}]},
      {
      element: <AppLayout/>,
      children: [
        {index: true, element: <Navigate to="/home" replace/>},
        {path: 'home', element: <Home/>},
        {path: 'scan/patient', element: <PatientSearch/>},
        {path: 'drafts', element: <CaseList kind="drafts"/>},
        {path: 'transfers', element: <CaseList kind="transfers"/>},
        {path: 'queue', element: <RequireSession physician/>, children: [{index: true, element: <ReviewQueue/>}]},
        {path: 'capture/:caseId', element: <CaptureCaseLayout/>, children: [
          {index: true, element: <Navigate to="pages" replace/>},
          {path: 'pages', element: <CapturePages/>},
          {path: 'processing', element: <Processing/>},
          {path: 'overview', element: <ReviewScreen/>},
          {path: 'submitted', element: <Submitted/>},
          {path: 'done', element: <Done/>},
          {path: 'summary', element: <Summary/>},
          {element: <RequireSession physician/>, children: [
            {path: 'items/:itemId', element: <ItemEditor/>},
          ]},
        ]},
        {path: '*', element: <Navigate to="/home" replace/>},
      ],
      },
    ],
  },
]);

createRoot(document.getElementById('root')!).render(<AuthProvider><RouterProvider router={router}/></AuthProvider>);

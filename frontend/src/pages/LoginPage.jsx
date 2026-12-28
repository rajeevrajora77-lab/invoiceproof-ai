import { Link } from 'react-router'

import AuthForm from '../components/common/AuthForm'
import { useAuth } from '../context/AuthContext'

const FIELDS = [
  { name: 'email', label: 'Email', type: 'email', autoComplete: 'email' },
  { name: 'password', label: 'Password', type: 'password', autoComplete: 'current-password' },
]

export default function LoginPage() {
  const { login, expired } = useAuth()
  return (
    <AuthForm
      title="Sign in"
      notice={expired && 'Your session has expired. Sign in again.'}
      fields={FIELDS}
      submitLabel="Sign in"
      onSubmit={login}
      footer={
        <>
          New here?{' '}
          <Link to="/register" className="font-medium text-teal-800 underline">
            Create an account
          </Link>
        </>
      }
    />
  )
}

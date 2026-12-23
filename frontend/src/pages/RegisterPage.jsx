import { Link } from 'react-router'

import AuthForm from '../components/common/AuthForm'
import { useAuth } from '../context/AuthContext'

const FIELDS = [
  { name: 'full_name', label: 'Full name', autoComplete: 'name', maxLength: 120 },
  {
    name: 'organisation_name',
    label: 'Business name',
    autoComplete: 'organization',
    maxLength: 200,
  },
  { name: 'email', label: 'Email', type: 'email', autoComplete: 'email' },
  {
    name: 'password',
    label: 'Password',
    type: 'password',
    autoComplete: 'new-password',
    minLength: 10,
    maxLength: 128,
    hint: 'At least 10 characters, with a letter and a number or symbol.',
  },
]

export default function RegisterPage() {
  const { register } = useAuth()
  return (
    <AuthForm
      title="Create an account"
      fields={FIELDS}
      submitLabel="Create account"
      onSubmit={register}
      footer={
        <>
          Already registered?{' '}
          <Link to="/login" className="font-medium text-teal-800 underline">
            Sign in
          </Link>
        </>
      }
    />
  )
}

"""Pure backend admission checks; no native command or systemd action."""
import unittest

import linux_systemd_backend_v1 as backend
import trial_coordinator_v1 as flow


class PackageDeltaTests(unittest.TestCase):
    ACL=['acl','amd64','2.3.2-1build1.1','install ok installed']
    BASE=['base-files','amd64','13ubuntu10.3','install ok installed']

    def test_approved_acl_install_and_already_installed_noop(self):
        self.assertTrue(backend.approved_package_delta([self.BASE],
            [self.BASE,self.ACL]))
        self.assertTrue(backend.approved_package_delta([self.BASE,self.ACL],
            [self.BASE,self.ACL]))

    def test_upgrade_removal_duplicate_malformed_and_wrong_acl_rejected(self):
        cases=[([self.BASE],[['base-files','amd64','13ubuntu10.4','install ok installed'],self.ACL]),
               ([self.BASE,self.ACL],[self.ACL]),
               ([self.BASE],[self.BASE,self.ACL,self.ACL]),
               ([self.BASE],[self.BASE,['acl','amd64','bad','install ok installed']]),
               ([self.BASE],[self.BASE,['acl','amd64','2.3.2-1build1.1']]),
               ([self.BASE],[self.BASE,['other','amd64','1','install ok installed'],self.ACL])]
        for before,after in cases:
            with self.subTest(after=after),self.assertRaises(flow.CoordinationFailure):
                backend.approved_package_delta(before,after)


if __name__=='__main__':unittest.main()
